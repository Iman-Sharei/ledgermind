"""Spend-style profile: compressed 1–2 month summary the advisor reasons over (per currency)."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from actlog import log_event
from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.agent_ui.models import SpendProfile
from apps.agent_ui.services.hydrate import hydrate_context
from apps.ledger.models import Transaction
from apps.utils import audit_constants

ZERO = Decimal("0.00")
PROFILE_MAX_AGE = timedelta(hours=12)


def _avg(values: list[Decimal]) -> Decimal:
    if not values:
        return ZERO
    return (sum(values) / Decimal(len(values))).quantize(Decimal("0.01"))


def _trend(nets: list[Decimal]) -> str:
    if len(nets) < 2:
        return "flat"
    if nets[-1] > nets[0] + Decimal("1"):
        return "improving"
    if nets[-1] < nets[0] - Decimal("1"):
        return "worsening"
    return "flat"


def _currency_stats(hydrated: dict, ccy: str) -> dict:
    """
    Averages use complete months that have activity in `ccy`; if none, the current month-to-date.
    ponytail: month-to-date is not annualised (noisy early in the month); upgrade = pace projection.
    """
    full = [m for m in hydrated["months"] if not m["partial"] and ccy in m["by_currency"]]
    sample = full or [m for m in hydrated["months"] if m["partial"] and ccy in m["by_currency"]]
    incomes = [Decimal(m["by_currency"][ccy]["income"]) for m in sample]
    expenses = [Decimal(m["by_currency"][ccy]["expense"]) for m in sample]
    nets = [Decimal(m["by_currency"][ccy]["net"]) for m in sample]
    cash = Decimal(hydrated["balances_by_currency"].get(ccy, "0"))
    due = hydrated["obligations_30d"].get(ccy, {})
    payable = Decimal(due.get("payable", "0"))
    receivable = Decimal(due.get("receivable", "0"))
    fixed = Decimal(hydrated["fixed_monthly_by_currency"].get(ccy, "0"))
    return {
        "avg_income": str(_avg(incomes)),
        "avg_expense": str(_avg(expenses)),
        "avg_net": str(_avg(nets)),
        "net_trend": _trend(nets),
        "months_sampled": len(sample),
        "cash": str(cash),
        "obligations_30d": str(payable),
        "receivables_30d": str(receivable),
        "fixed_monthly": str(fixed),
        "buffer_after_obligations": str((cash - payable).quantize(Decimal("0.01"))),
    }


def build_spend_profile(*, user) -> SpendProfile:
    hydrated = hydrate_context(user=user, months=2)
    primary = hydrated["primary_currency"]
    currencies = sorted(
        {c for m in hydrated["months"] for c in m["by_currency"]}
        | set(hydrated["balances_by_currency"])
        | {primary}
    )
    by_currency = {ccy: _currency_stats(hydrated, ccy) for ccy in currencies}
    p = by_currency[primary]

    top: dict[str, Decimal] = {}
    for m in hydrated["months"]:
        for row in m.get("breakdown") or []:
            name = row.get("name") or str(row.get("category_id"))
            top[name] = top.get(name, ZERO) + Decimal(str(row.get("amount") or 0))
    ranked = sorted(top.items(), key=lambda kv: kv[1], reverse=True)[:8]

    today = timezone.localdate()
    window_start = today - timedelta(days=62)
    earliest = (
        Transaction.objects.filter(user=user, occurred_on__gte=window_start)
        .order_by("occurred_on")
        .values_list("occurred_on", flat=True)
        .first()
    )
    months_covered = sum(1 for m in hydrated["months"] if m["by_currency"])
    if earliest and (today - earliest).days >= 25:
        months_covered = max(months_covered, 1)
    ready = (
        months_covered >= settings.AGENT_PROFILE_MIN_MONTHS
        and hydrated["recent_txn_count_62d"] >= settings.AGENT_PROFILE_MIN_TXNS
    )

    profile_json = {
        # primary-currency shortcuts (kept for existing clients)
        "avg_income": p["avg_income"],
        "avg_expense": p["avg_expense"],
        "avg_net": p["avg_net"],
        "net_trend": p["net_trend"],
        "primary_currency": primary,
        "currencies": currencies,
        "by_currency": by_currency,
        "top_categories": [{"name": n, "amount": str(a)} for n, a in ranked],
        "fixed_obligations": hydrated["open_installments"],
        "upcoming_cheques": hydrated["upcoming_cheques"],
        "overdue_cheques": hydrated["overdue_cheques"],
        "cash_buffer_estimate": {c: s["cash"] for c, s in by_currency.items()},
        "buffer_after_fixed": {c: s["buffer_after_obligations"] for c, s in by_currency.items()},
        "budget_pressure": [b for b in hydrated["budgets"] if float(b.get("progress") or 0) >= 0.8],
        "hydrate_snapshot": {
            "as_of": hydrated["as_of"],
            "recent_txn_count_62d": hydrated["recent_txn_count_62d"],
        },
    }

    obj, _ = SpendProfile.objects.update_or_create(
        user=user,
        defaults={
            "window_start": earliest or window_start,
            "window_end": today,
            "months_covered": months_covered,
            "ready": ready,
            "profile_json": profile_json,
            "computed_at": timezone.now(),
        },
    )
    log_event(
        audit_constants.AGENT_PROFILE_REBUILT,
        user=user,
        metadata={"ready": ready, "months_covered": months_covered},
    )
    return obj


def rebuild_all_profiles(*, limit: int | None = None) -> int:
    qs = get_user_model().objects.filter(is_active=True).order_by("id")
    if limit:
        qs = qs[:limit]
    count = 0
    for user in qs.iterator():
        build_spend_profile(user=user)
        count += 1
    return count


def get_or_build_profile(*, user) -> SpendProfile:
    profile = SpendProfile.objects.filter(user=user).first()
    if profile is None or profile.computed_at is None or timezone.now() - profile.computed_at > PROFILE_MAX_AGE:
        return build_spend_profile(user=user)
    return profile


def invalidate_profile(*, user_id: int) -> None:
    """Mark stale so the next read rebuilds (cheap; called when the ledger changes)."""
    SpendProfile.objects.filter(user_id=user_id).update(computed_at=None)
