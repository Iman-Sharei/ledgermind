"""
FX rates pipeline: a JSON rate feed (FX_RATES_URL, refreshed by beat) or rates entered in Django admin.

`get_rate` returns the newest stored rate no older than FX_RATE_MAX_AGE_DAYS (direct, else the
inverse). The ledger never invents a rate: without one, a cross-currency transfer needs the user's
own rate or received amount, and net worth is simply not shown.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from actlog import log_event
from django.conf import settings
from django.utils import timezone

from apps.ledger.models import FxRate
from apps.utils import audit_constants
from apps.utils.money import q2

logger = logging.getLogger(__name__)

RATE_Q = Decimal("0.0000000001")  # FxRate.rate has 10 decimal places


@dataclass(frozen=True)
class Rate:
    base: str
    quote: str
    rate: Decimal
    as_of: date
    source: str


def provider_configured() -> bool:
    return bool(settings.FX_RATES_URL)


def _dig(data, path: str):
    for part in [p for p in (path or "").split(".") if p]:
        data = data[part]
    return data


def fetch_rates(base: str) -> dict[str, Decimal]:
    """One request to the configured feed → {quote: rate} for the supported currencies."""
    import httpx

    headers = {"User-Agent": "LedgerMind-FX/1"}
    if settings.FX_RATES_API_KEY and settings.FX_RATES_API_KEY_HEADER:
        headers[settings.FX_RATES_API_KEY_HEADER] = settings.FX_RATES_API_KEY
    url = settings.FX_RATES_URL.format(base=base, key=settings.FX_RATES_API_KEY)
    response = httpx.get(url, headers=headers, timeout=settings.FX_RATES_TIMEOUT_SECONDS)
    response.raise_for_status()
    table = _dig(response.json(), settings.FX_RATES_JSON_PATH)
    rates: dict[str, Decimal] = {}
    for quote in settings.LEDGERMIND_CURRENCIES:
        if quote == base or quote not in table:
            continue
        try:
            value = Decimal(str(table[quote]))
        except (InvalidOperation, ValueError):
            continue
        if value.is_finite() and value > 0:
            rates[quote] = value.quantize(RATE_Q)
    return rates


def refresh_rates(*, today: date | None = None) -> int:
    """Store today's feed rates for every supported pair. No feed configured → no-op."""
    if not provider_configured():
        return 0
    today = today or timezone.localdate()
    stored = 0
    for base in settings.LEDGERMIND_CURRENCIES:
        try:
            table = fetch_rates(base)
        except Exception as exc:  # never log the URL: it may carry the API key
            logger.warning("FX feed failed for %s: %s", base, type(exc).__name__)
            continue
        for quote, value in table.items():
            FxRate.objects.update_or_create(base=base, quote=quote, as_of=today, defaults={"rate": value, "source": "feed"})
            stored += 1
    if stored:
        log_event(audit_constants.LEDGER_FX_RATES_REFRESHED, metadata={"rates": stored, "as_of": today.isoformat()})
    return stored


def get_rate(base: str, quote: str, *, on: date | None = None) -> Rate | None:
    on = on or timezone.localdate()
    if base == quote:
        return Rate(base, quote, Decimal("1"), on, "identity")
    window = {"as_of__lte": on, "as_of__gte": on - timedelta(days=settings.FX_RATE_MAX_AGE_DAYS)}
    row = FxRate.objects.filter(base=base, quote=quote, **window).order_by("-as_of").first()
    if row is not None:
        return Rate(base, quote, row.rate, row.as_of, row.source)
    inverse = FxRate.objects.filter(base=quote, quote=base, **window).order_by("-as_of").first()
    if inverse is not None and inverse.rate > 0:
        return Rate(base, quote, (Decimal("1") / inverse.rate).quantize(RATE_Q), inverse.as_of, inverse.source)
    return None


def convert(amount: Decimal, base: str, quote: str, *, on: date | None = None) -> Decimal | None:
    rate = get_rate(base, quote, on=on)
    return None if rate is None else q2(amount * rate.rate)


def net_worth(*, totals: dict[str, Decimal], currency: str | None) -> dict | None:
    """Σ balances in `currency` — only when several currencies are held and every one has a rate."""
    if not currency or len(totals) < 2:
        return None
    total, oldest = Decimal("0"), None
    for ccy, amount in totals.items():
        rate = get_rate(ccy, currency)
        if rate is None:
            return None
        total += amount * rate.rate
        if rate.source != "identity" and (oldest is None or rate.as_of < oldest):
            oldest = rate.as_of
    return {"currency": currency, "amount": str(q2(total)), "as_of": oldest.isoformat() if oldest else None}
