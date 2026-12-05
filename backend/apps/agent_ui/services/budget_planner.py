"""Propose monthly budget limits from the user's own recent spend (confirm-to-apply)."""

from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from django.utils import timezone

from apps.agent_ui.services.hydrate import hydrate_context
from apps.budget.models import BudgetLimit

# "Nice" rounding step per currency so limits read like a human set them.
ROUNDING_STEP = {"AMD": Decimal("1000"), "RUB": Decimal("100"), "EUR": Decimal("10"), "USD": Decimal("10"), "GBP": Decimal("10")}


def nice_round_up(value: Decimal, currency: str) -> Decimal:
    step = ROUNDING_STEP.get(currency, Decimal("10"))
    if value <= 0:
        return step
    return ((value / step).to_integral_value(rounding=ROUND_CEILING) * step).quantize(Decimal("0.01"))


def nice_round_down(value: Decimal, currency: str) -> Decimal:
    step = ROUNDING_STEP.get(currency, Decimal("10"))
    if value <= 0:
        return Decimal("0.00")
    return ((value / step).to_integral_value(rounding=ROUND_FLOOR) * step).quantize(Decimal("0.01"))


def propose_budget_plan(
    *,
    user,
    year: int | None = None,
    month: int | None = None,
    savings_pct: int = 10,
    max_categories: int = 5,
    hydrated: dict | None = None,
) -> dict:
    today = timezone.localdate()
    year, month = year or today.year, month or today.month
    savings_pct = max(0, min(int(savings_pct), 50))
    hydrated = hydrated or hydrate_context(user=user, months=2)
    currency = hydrated["primary_currency"]

    full_months = [m for m in hydrated["months"] if not m["partial"]]
    sample = [m for m in full_months if m["breakdown"]] or [m for m in hydrated["months"] if m["breakdown"]]
    totals: dict[int, dict] = {}
    for m in sample:
        for row in m["breakdown"]:
            if row["category_id"] is None:
                continue
            slot = totals.setdefault(row["category_id"], {"name": row["name"], "sum": Decimal("0")})
            slot["sum"] += Decimal(row["amount"])

    budgeted = set(
        BudgetLimit.objects.filter(user=user, year=year, month=month, account__isnull=True, currency=currency).values_list(
            "category_id", flat=True
        )
    )
    months_n = max(len(sample), 1)
    factor = Decimal(100 - savings_pct) / Decimal(100)
    items = []
    for cid, slot in sorted(totals.items(), key=lambda kv: kv[1]["sum"], reverse=True):
        if cid in budgeted:
            continue
        average = (slot["sum"] / months_n).quantize(Decimal("0.01"))
        if average <= 0:
            continue
        items.append(
            {
                "category_id": cid,
                "name": slot["name"],
                "average": str(average),
                "limit": str(nice_round_up(average * factor, currency)),
            }
        )
        if len(items) >= max_categories:
            break
    return {
        "year": year,
        "month": month,
        "currency": currency,
        "months_sampled": len(sample),
        "savings_pct": savings_pct,
        "items": items,
    }


def plan_actions(plan: dict, locale: str) -> list[dict]:
    """Planner output → `upsert_budget_limit` proposals (one per category)."""
    from apps.agent_ui.services.i18n import t

    return [
        {
            "type": "upsert_budget_limit",
            "label": t("action_set_budget", locale, limit=item["limit"], currency=plan["currency"], name=item["name"]),
            "payload": {
                "category_id": item["category_id"],
                "limit_amount": item["limit"],
                "currency": plan["currency"],
                "year": plan["year"],
                "month": plan["month"],
            },
        }
        for item in plan["items"]
    ]


def plan_summary(plan: dict, locale: str) -> str:
    from apps.agent_ui.services.i18n import t

    if not plan["items"]:
        return t("budget_plan_empty", locale)
    return t("budget_plan_summary", locale, count=len(plan["items"]), months=plan["months_sampled"], pct=plan["savings_pct"])
