"""
Single seam to the chat model. Everything that talks to an LLM goes through here so that
timeouts, retries, JSON parsing and offline fallback behave the same everywhere.
Tests monkeypatch `get_chat_model` with a scripted fake.

Resilience (ADR 0005), all in `call_model`:
- the SDK's own retries are off; transient errors (timeouts, connection drops, 408/409/429/5xx) are retried
  `AGENT_LLM_MAX_RETRIES` times with exponential backoff + full jitter, never past the caller's deadline;
- a circuit breaker shared through the cache: `AGENT_LLM_BREAKER_THRESHOLD` failed calls within the window
  open it for the cooldown; while open no call is made (rules answer); after the cooldown one probe call
  is let through and its outcome closes or re-opens the breaker;
- spend caps and usage (tokens, cost) go through the current `runs.RunMeter`.
"""

from __future__ import annotations

import json
import logging
import random
import re
import time
from typing import Any

from django.conf import settings
from django.core.cache import cache

from apps.agent_ui.services import runs
from apps.agent_ui.services.guardrails import defang
from apps.utils import metrics

logger = logging.getLogger(__name__)

_BREAKER_FAILURES = "agent:llm:breaker:failures"
_BREAKER_OPEN = "agent:llm:breaker:open"
_BREAKER_PROBE = "agent:llm:breaker:probe"
_TRANSIENT_STATUS = {408, 409, 429, 500, 502, 503, 504}

_JSON_OBJECT = re.compile(r"\{.*\}", re.S)


def llm_available() -> bool:
    return bool(settings.OPENAI_API_KEY)


def get_chat_model(*, temperature: float = 0.2):
    """Configured ChatOpenAI or None (offline / no key / import failure)."""
    if not llm_available():
        return None
    try:
        from langchain_openai import ChatOpenAI
    except Exception as exc:  # pragma: no cover - dependency missing
        logger.warning("langchain_openai unavailable: %s", exc)
        return None
    kwargs: dict[str, Any] = {
        "model": settings.OPENAI_MODEL,
        "api_key": settings.OPENAI_API_KEY,
        "temperature": temperature,
        "timeout": settings.AGENT_LLM_TIMEOUT_SECONDS,
        "max_retries": 0,  # call_model retries with jitter and a deadline
        "max_tokens": settings.AGENT_LLM_MAX_OUTPUT_TOKENS,
    }
    if settings.OPENAI_BASE_URL:
        kwargs["base_url"] = settings.OPENAI_BASE_URL
    return ChatOpenAI(**kwargs)


# ---------------------------------------------------------------- circuit breaker


def breaker_open() -> bool:
    """True while calls are being short-circuited. After the cooldown one caller wins the probe slot."""
    if not cache.get(_BREAKER_OPEN):
        return False
    return not cache.add(_BREAKER_PROBE, 1, timeout=settings.AGENT_LLM_BREAKER_COOLDOWN_SECONDS)


def _breaker_success() -> None:
    if cache.get(_BREAKER_OPEN) or cache.get(_BREAKER_FAILURES):
        cache.delete_many([_BREAKER_OPEN, _BREAKER_FAILURES, _BREAKER_PROBE])
        metrics.set_gauge("llm_circuit", 0)


def _breaker_failure() -> None:
    cache.add(_BREAKER_FAILURES, 0, timeout=settings.AGENT_LLM_BREAKER_WINDOW_SECONDS)
    try:
        failures = cache.incr(_BREAKER_FAILURES)
    except ValueError:  # expired between add and incr
        cache.set(_BREAKER_FAILURES, 1, timeout=settings.AGENT_LLM_BREAKER_WINDOW_SECONDS)
        failures = 1
    probing = cache.get(_BREAKER_OPEN) is not None
    if probing or failures >= settings.AGENT_LLM_BREAKER_THRESHOLD:
        # the open flag outlives the cooldown so a probe (not a stampede) tests the provider afterwards
        cache.set(_BREAKER_OPEN, 1, timeout=settings.AGENT_LLM_BREAKER_COOLDOWN_SECONDS * 10)
        cache.set(_BREAKER_PROBE, 1, timeout=settings.AGENT_LLM_BREAKER_COOLDOWN_SECONDS)
        metrics.set_gauge("llm_circuit", 1)
        logger.warning("LLM circuit breaker open", extra={"fields": {"failures": failures}})


def reset_breaker() -> None:
    cache.delete_many([_BREAKER_OPEN, _BREAKER_FAILURES, _BREAKER_PROBE])


# ---------------------------------------------------------------- calls


def is_transient(exc: BaseException) -> bool:
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return True
    status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    if isinstance(status, int):
        return status in _TRANSIENT_STATUS
    name = type(exc).__name__
    return name in {"APITimeoutError", "APIConnectionError", "RateLimitError", "InternalServerError", "ReadTimeout", "ConnectTimeout"}


def backoff_delay(attempt: int) -> float:
    """Full jitter: uniform in [0, min(cap, base * 2^attempt)]."""
    ceiling = min(settings.AGENT_LLM_BACKOFF_MAX_SECONDS, settings.AGENT_LLM_BACKOFF_BASE_SECONDS * (2**attempt))
    return random.uniform(0, ceiling)  # noqa: S311 - jitter, not security


def call_model(runnable, messages: list, *, deadline: float | None = None):
    """
    Invoke `runnable` with retries, breaker and spend caps. Returns the AIMessage, or None when the call was
    skipped or failed (the reason is noted on the current run so the rules answer can say why).
    """
    meter = runs.current()
    if breaker_open():
        metrics.inc("llm_calls", outcome="short_circuited")
        if meter:
            meter.note_fallback("breaker_open")
        return None
    if meter and meter.block_reason():
        metrics.inc("llm_calls", outcome="capped")
        return None
    attempts = 1 + max(settings.AGENT_LLM_MAX_RETRIES, 0)
    for attempt in range(attempts):
        started = time.monotonic()
        try:
            response = runnable.invoke(messages)
        except Exception as exc:
            transient = is_transient(exc)
            metrics.inc("llm_calls", outcome="transient_error" if transient else "error")
            logger.warning(
                "LLM call failed",
                extra={"fields": {"attempt": attempt + 1, "error": type(exc).__name__, "seconds": round(time.monotonic() - started, 2)}},
            )
            delay = backoff_delay(attempt)
            out_of_time = deadline is not None and time.monotonic() + delay >= deadline
            if transient and attempt + 1 < attempts and not out_of_time:
                time.sleep(delay)
                continue
            _breaker_failure()
            if meter:
                meter.record_failure()
            return None
        _breaker_success()
        metrics.inc("llm_calls", outcome="ok")
        if meter:
            model = (getattr(response, "response_metadata", None) or {}).get("model_name") or settings.OPENAI_MODEL
            meter.record_call(response=response, model=str(model))
        return response
    return None  # pragma: no cover - loop always returns


def message_text(message) -> str:
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # content blocks
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
    return str(content)


def parse_json_object(text: str) -> dict | None:
    """Extract the first JSON object from model output (tolerates ```json fences / prose)."""
    if not text:
        return None
    match = _JSON_OBJECT.search(text)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except (json.JSONDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def invoke_json(messages: list, *, model=None) -> dict | None:
    """One-shot structured call. Returns None on any failure so callers fall back deterministically."""
    model = model or get_chat_model()
    if model is None:
        return None
    response = call_model(model, messages, deadline=time.monotonic() + settings.AGENT_LLM_TIMEOUT_SECONDS * 2)
    if response is None:
        return None
    data = parse_json_object(message_text(response))
    if data is None and (meter := runs.current()):
        meter.note_fallback("invalid_output")
    return data


def run_tool_loop(*, model, tools: list, messages: list, max_steps: int, deadline_seconds: float) -> dict | None:
    """
    Bounded ReAct loop: the model may call read-only tools up to `max_steps` times within
    `deadline_seconds`, then must answer with a JSON object. Any failure → None.
    """
    from langchain_core.messages import ToolMessage

    by_name = {t.name: t for t in tools}
    try:
        bound = model.bind_tools(tools)
    except Exception as exc:
        logger.warning("Model does not support tool calling: %s", exc)
        return invoke_json(messages, model=model)

    started = time.monotonic()
    deadline = started + deadline_seconds
    meter = runs.current()
    history = list(messages)
    for step in range(max_steps + 1):
        if time.monotonic() > deadline:
            logger.info("Agent tool loop hit its wall-clock budget at step %s", step)
            if meter:
                meter.note_fallback("llm_error")
            return None
        ai = call_model(bound, history, deadline=deadline)
        if ai is None:
            return None
        calls = getattr(ai, "tool_calls", None) or []
        if not calls:
            data = parse_json_object(message_text(ai))
            if data is None and meter:
                meter.note_fallback("invalid_output")
            return data
        if step == max_steps:
            logger.info("Agent tool loop exhausted %s steps", max_steps)
            if meter:
                meter.note_fallback("invalid_output")
            return None
        history.append(ai)
        for call in calls:
            if meter:
                meter.tools.append(str(call.get("name"))[:64])
            tool = by_name.get(call.get("name"))
            if tool is None:
                result = json.dumps({"error": f"unknown tool {call.get('name')}"})
            else:
                try:
                    result = tool.invoke(call.get("args") or {})
                except Exception as exc:  # tool bugs must not crash the request
                    result = json.dumps({"error": str(exc)[:200]})
            # tool output carries user-authored titles / names: same defanging as the prompt context
            history.append(ToolMessage(content=defang(str(result)[:8000]), tool_call_id=call.get("id") or call.get("name")))
    return None
