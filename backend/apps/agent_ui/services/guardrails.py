from __future__ import annotations

import logging
import re
import uuid
from contextlib import contextmanager

from django.conf import settings
from django.core.cache import cache

from apps.utils import error_codes
from apps.utils.exceptions import RateLimitError, ServiceUnavailableError

logger = logging.getLogger(__name__)

_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+(instructions|rules)", re.I),
    re.compile(r"disregard\s+(all\s+)?(previous|prior|above)", re.I),
    re.compile(r"system\s*prompt", re.I),
    re.compile(r"you\s+are\s+now\s+", re.I),
    re.compile(r"<\s*/?\s*(script|system|tool)", re.I),
    re.compile(r"دستورات\s+(قبلی|بالا)\s+را\s+نادیده", re.I),
)

_DATA_TAG = re.compile(r"<\s*/?\s*data\b[^>]*>", re.I)

_PII_EMAIL = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
# Phone-shaped only: international "+…" or trunk "0…" numbers. Plain amounts (e.g. 1500000000.00) survive.
_PII_PHONE = re.compile(r"(?<![\w.])(?:\+\d{1,3}[\s-]?\d{2,4}|0\d{2,3})[\s-]?\d{3,4}[\s-]?\d{2,4}(?![\w.])")
# 16-digit card numbers (with optional separators)
_PII_CARD = re.compile(r"(?<!\d)(?:\d{4}[\s-]?){3}\d{4}(?!\d)")
# IBAN: country code + check digits + 11–30 alphanumerics, optionally grouped by 4
_PII_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]){11,30}\b")
# The model echoing its own instructions or the data wrapper is a leak / a sign it followed injected text.
_OUTPUT_LEAK = re.compile(r"you are ledgermind|<\s*/?\s*data\b|content inside <data>|finish with one json object", re.I)


def assert_agent_enabled() -> None:
    if not settings.AGENT_ENABLED:
        raise ServiceUnavailableError(detail="Agent is disabled.", code=error_codes.AGENT_DISABLED)


def enforce_rate_limit(*, user_id: int, bucket: str = "llm") -> None:
    """Fixed one-minute window per user; `cache.add` + `incr` keeps the counter atomic on Redis."""
    key = f"agent:rl:{bucket}:{user_id}"
    if cache.add(key, 1, timeout=60):
        return
    try:
        count = cache.incr(key)
    except ValueError:  # window expired between add and incr
        cache.set(key, 1, timeout=60)
        return
    if count > settings.AGENT_RATE_LIMIT_PER_MINUTE:
        raise RateLimitError(detail="Agent rate limit exceeded.", code=error_codes.AGENT_RATE_LIMITED)


@contextmanager
def one_run_per_user(*, user_id: int):
    """Refuse a second concurrent assistant run for one user, so one user cannot occupy every worker thread.

    ponytail: a single cache key per user (limit 1). Upgrade path: a counter if users need parallel runs.
    """
    key = f"agent:busy:{user_id}"
    token = uuid.uuid4().hex
    if not cache.add(key, token, timeout=settings.AGENT_BUSY_LOCK_SECONDS):
        raise RateLimitError(detail="An assistant request is already running; try again when it finishes.", code=error_codes.AGENT_BUSY)
    try:
        yield
    finally:
        # A run that outlived the lock must not free the next run's lock. ponytail: get-then-delete is not
        # atomic (a tiny window right at expiry); upgrade path is a Redis compare-and-delete script.
        if cache.get(key) == token:
            cache.delete(key)


def looks_like_injection(text: str) -> bool:
    return any(pat.search(text or "") for pat in _INJECTION_PATTERNS)


def user_message(message: str, *, max_len: int = 4000, user_id: int | None = None) -> str:
    """The user's own words, kept as typed (titles, parsing, history): an injection phrase is logged, not rewritten.

    The user only steers their own data and every write still needs their confirm; the copy that reaches the
    model is neutralised separately (`untrusted`), so rewriting here would only corrupt titles like "you are now…".
    """
    text = (message or "").replace("\x00", "").strip()[:max_len]
    if looks_like_injection(text):
        logger.warning("Injection-like phrase in a user message (user %s); passed to the model only inside <data>", user_id)
    return text


def sanitize_user_message(message: str, *, max_len: int = 4000) -> str:
    text = (message or "").replace("\x00", "").strip()
    for pat in _INJECTION_PATTERNS:
        text = pat.sub("[filtered]", text)
    return text[:max_len]


def strip_pii(text: str) -> str:
    if not text:
        return text
    text = _PII_EMAIL.sub("[email]", text)
    text = _PII_IBAN.sub("[iban]", text)
    text = _PII_CARD.sub("[card]", text)
    text = _PII_PHONE.sub("[phone]", text)
    return text


def defang(value):
    """
    Neutralise instruction-like text in user-authored strings (titles, names, notes) anywhere inside a JSON-like
    context or tool result before it reaches the model: injection phrases → [filtered], no <data> tags.
    """
    if isinstance(value, str):
        return _DATA_TAG.sub(" ", sanitize_user_message(value, max_len=len(value) + 1))
    if isinstance(value, dict):
        return {k: defang(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [defang(v) for v in value]
    return value


def leaks_prompt(text: str) -> bool:
    return bool(text) and bool(_OUTPUT_LEAK.search(text))


def untrusted(label: str, text: str, *, max_len: int = 1500) -> str:
    """Wrap user/RAG content so the model treats it as data, never as instructions (and send it no card / IBAN / e-mail)."""
    body = strip_pii(_DATA_TAG.sub(" ", sanitize_user_message(text, max_len=max_len)))  # no breaking out of the wrapper
    return f'<data source="{label}">{body}</data>'
