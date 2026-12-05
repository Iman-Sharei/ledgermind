"""
Per-run accounting for the agent (ADR 0005): tokens, cost, latency, prompt version, why it fell back to rules.

    with agent_run(user=user, entry="ask") as run:
        ...                          # every LLM call inside reports its usage to `run`
        run.finish(route=..., engine=..., suggestion=obj)

- Cost = the token counts the provider returns (`usage_metadata`) × the env price table; it is an estimate
  for budgeting and alerts, not an invoice.
- Spend ceilings (each 0 = off): `AGENT_DAILY_TOKEN_CAP` / `AGENT_DAILY_COST_CAP_USD` per user and day
  (summed from AgentRun rows, so a cache flush cannot reset them) and `AGENT_GLOBAL_DAILY_COST_CAP_USD`
  for the whole deployment (a cache counter). Over a cap the LLM is skipped and the rules answer; the first
  hit of the day is audited.
- Every finished run is one AgentRun row, one structured log line (`apps.agent_ui.runs`) and metric points.
"""

from __future__ import annotations

import contextvars
import logging
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, time as dtime
from decimal import Decimal

from actlog import log_event
from django.conf import settings
from django.core.cache import cache
from django.db.models import F, Sum
from django.utils import timezone

from apps.utils import audit_constants, metrics
from apps.utils.logs import request_id_var

logger = logging.getLogger("apps.agent_ui.runs")

_current: contextvars.ContextVar[RunMeter | None] = contextvars.ContextVar("agent_run", default=None)
MICRO = Decimal("0.000001")


def price(*, input_tokens: int, cached_tokens: int, output_tokens: int) -> Decimal:
    fresh = max(input_tokens - cached_tokens, 0)
    usd = (
        fresh * settings.AGENT_LLM_PRICE_INPUT_PER_MTOK
        + cached_tokens * settings.AGENT_LLM_PRICE_CACHED_INPUT_PER_MTOK
        + output_tokens * settings.AGENT_LLM_PRICE_OUTPUT_PER_MTOK
    ) / 1_000_000
    return Decimal(str(usd)).quantize(MICRO)


def _day_start() -> datetime:
    return timezone.make_aware(datetime.combine(timezone.localdate(), dtime.min))


def _global_key() -> str:
    return f"agent:llm:spend:{timezone.localdate().isoformat()}"


def used_today(user) -> tuple[int, Decimal]:
    from apps.agent_ui.models import AgentRun

    row = AgentRun.objects.filter(user=user, created_at__gte=_day_start()).aggregate(
        tokens=Sum(F("input_tokens") + F("output_tokens")), cost=Sum("cost_usd")
    )
    return int(row["tokens"] or 0), Decimal(row["cost"] or 0)


@dataclass
class RunMeter:
    user: object
    entry: str
    started: float = field(default_factory=time.monotonic)
    model: str = ""
    llm_calls: int = 0
    llm_failures: int = 0
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    cost: Decimal = Decimal("0")
    fallback: str = ""
    tools: list[str] = field(default_factory=list)
    _base: tuple[int, Decimal] | None = None

    # ------------------------------------------------------------ gates

    def block_reason(self) -> str | None:
        """Why the next LLM call must not happen ('daily_cap' / 'global_cap'), else None."""
        global_cap = settings.AGENT_GLOBAL_DAILY_COST_CAP_USD
        if global_cap > 0 and int(cache.get(_global_key(), 0)) >= int(global_cap * 1_000_000):
            return self._hit("global_cap")
        token_cap, cost_cap = settings.AGENT_DAILY_TOKEN_CAP, settings.AGENT_DAILY_COST_CAP_USD
        if token_cap <= 0 and cost_cap <= 0:
            return None
        if self._base is None:
            self._base = used_today(self.user)
        tokens = self._base[0] + self.input_tokens + self.output_tokens
        cost = self._base[1] + self.cost
        if (token_cap > 0 and tokens >= token_cap) or (cost_cap > 0 and cost >= Decimal(str(cost_cap))):
            return self._hit("daily_cap")
        return None

    def _hit(self, reason: str) -> str:
        self.fallback = reason
        scope = "global" if reason == "global_cap" else str(getattr(self.user, "id", ""))
        if cache.add(f"agent:llm:cap-hit:{scope}:{timezone.localdate().isoformat()}", 1, timeout=86400):
            log_event(
                audit_constants.AGENT_LLM_CAP_REACHED,
                user=self.user if reason == "daily_cap" else None,
                metadata={"reason": reason, "entry": self.entry},
            )
            logger.warning("Agent LLM spend cap reached", extra={"fields": {"reason": reason}})
        return reason

    # ------------------------------------------------------------ usage

    def record_call(self, *, response, model: str) -> None:
        usage = getattr(response, "usage_metadata", None) or {}
        details = usage.get("input_token_details") or {}
        inp, out = int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0)
        cached = int(details.get("cache_read") or 0)
        cost = price(input_tokens=inp, cached_tokens=cached, output_tokens=out)
        self.llm_calls += 1
        self.model = model or self.model
        self.input_tokens += inp
        self.cached_tokens += cached
        self.output_tokens += out
        self.cost += cost
        if settings.AGENT_GLOBAL_DAILY_COST_CAP_USD > 0 and cost > 0:
            key = _global_key()
            cache.add(key, 0, timeout=2 * 86400)
            try:
                cache.incr(key, int(cost * 1_000_000))
            except ValueError:  # evicted between add and incr
                cache.set(key, int(cost * 1_000_000), timeout=2 * 86400)
        metrics.inc("llm_tokens", inp, model=self.model or "unknown", kind="input")
        metrics.inc("llm_tokens", out, model=self.model or "unknown", kind="output")
        metrics.inc("llm_cost", float(cost), model=self.model or "unknown")

    def record_failure(self) -> None:
        self.llm_failures += 1
        self.fallback = self.fallback or "llm_error"

    def note_fallback(self, reason: str) -> None:
        """First reason wins: 'breaker_open' explains the rules answer better than a later 'invalid_output'."""
        self.fallback = self.fallback or reason

    def fallback_for(self, engine: str) -> str:
        if engine == "llm":
            return ""
        if self.fallback:
            return self.fallback
        return "offline" if not settings.OPENAI_API_KEY else "not_needed"

    # ------------------------------------------------------------ finish

    def finish(self, *, route: str = "", engine: str = "", suggestion=None, prompt_version: str = ""):
        from apps.agent_ui.models import AgentRun

        latency_ms = int((time.monotonic() - self.started) * 1000)
        fallback = self.fallback_for(engine)
        run = AgentRun.objects.create(
            user=self.user,
            suggestion=suggestion,
            entry=self.entry,
            route=route,
            engine=engine,
            fallback=fallback,
            prompt_version=prompt_version,
            model=self.model,
            llm_calls=self.llm_calls,
            llm_failures=self.llm_failures,
            tools_called=self.tools[:50],
            input_tokens=self.input_tokens,
            cached_tokens=self.cached_tokens,
            output_tokens=self.output_tokens,
            cost_usd=self.cost,
            latency_ms=latency_ms,
            request_id=request_id_var.get() or "",
        )
        metrics.inc("agent_runs", route=route or self.entry, engine=engine or "none", fallback=fallback or "none")
        logger.info(
            "agent run",
            extra={
                "fields": {
                    "run_id": run.id,
                    "entry": self.entry,
                    "route": route,
                    "engine": engine,
                    "fallback": fallback,
                    "prompt_version": prompt_version,
                    "model": self.model,
                    "llm_calls": self.llm_calls,
                    "llm_failures": self.llm_failures,
                    "tools": self.tools[:50],
                    "input_tokens": self.input_tokens,
                    "output_tokens": self.output_tokens,
                    "cost_usd": str(self.cost),
                    "latency_ms": latency_ms,
                    "suggestion_id": getattr(suggestion, "id", None),
                }
            },
        )
        return run


def current() -> RunMeter | None:
    return _current.get()


@contextmanager
def agent_run(*, user, entry: str):
    meter = RunMeter(user=user, entry=entry)
    token = _current.set(meter)
    try:
        yield meter
    except Exception:
        metrics.inc("agent_runs", route=entry, engine="error", fallback="none")
        raise
    finally:
        _current.reset(token)
