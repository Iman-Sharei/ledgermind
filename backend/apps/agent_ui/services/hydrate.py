"""
RAGless context for the agent: plain SQL aggregates over ledger / dues / budget.
Everything is per currency — the agent must never add AMD to EUR.
"""

from __future__ import annotations

from calendar import monthrange
from collections import Counter
from datetime import timedelta
from decimal import Decimal

from django.db.models import F
from django.utils import timezone

from apps.budget.services import budget as budget_services
from apps.dues.models import Cheque, InstallmentPlan
from apps.dues.services.cheques import OPEN_STATUSES
from apps.dues.services.installments import due_date_for_step, monthly_equivalent, next_due_date, remaining_count
from apps.ledger.models import AccountBook, Transaction, TransactionType
from apps.reports.services.aggregates import category_breakdown, shift_month, totals_by_currency

ZERO = Decimal("0.00")
OBLIGATION_HORIZON_DAYS = 30


def cash_balances(*, user) -> list[dict]:
    return [
        {
            "account_id": a.id,
            "name": a.name,
            "currency": a.currency,
            "balance": str(a.balance),
            "track_balance": a.track_balance,
        }
        for a in AccountBook.objects.filter(user=user, is_archived=False).order_by("id")
    ]


def open_installments(*, user) -> list[dict]:
    out = []
    plans = InstallmentPlan.objects.filter(user=user, paid_count__lt=F("count")).order_by("start_date", "id")
    for plan in plans:
        due = next_due_date(plan)
        out.append(
            {
                "id": plan.id,
                "title": plan.title,
                "installment_amount": str(plan.installment_amount),
                "monthly_equivalent": str(monthly_equivalent(plan)),
                "currency": plan.currency,
                "direction": plan.direction,
                "remaining_count": remaining_count(plan),
                "paid_count": plan.paid_count,
                "count": plan.count,
                "interval": plan.interval,
                "next_due_date": due.isoformat() if due else None,
            }
        )
    return out


def _cheque_row(c: Cheque) -> dict:
    return {
        "id": c.id,
        "amount": str(c.amount),
        "currency": c.currency,
        "due_date": c.due_date.isoformat(),
        "direction": c.direction,
        "status": c.status,
        "party": c.party,
        "linked": bool(c.linked_transaction_id),
    }


def upcoming_cheques(*, user, within_days: int = 45) -> list[dict]:
    today = timezone.localdate()
    qs = Cheque.objects.filter(
        user=user,
        status__in=OPEN_STATUSES,
        due_date__gte=today,
        due_date__lte=today + timedelta(days=max(0, min(within_days, 366))),
    ).order_by("due_date", "id")
    return [_cheque_row(c) for c in qs]


def overdue_cheques(*, user) -> list[dict]:
    today = timezone.localdate()
    qs = Cheque.objects.filter(user=user, status__in=OPEN_STATUSES, due_date__lt=today).order_by("due_date", "id")
    return [_cheque_row(c) for c in qs]


def obligations_window(*, user, days: int = OBLIGATION_HORIZON_DAYS) -> dict[str, dict]:
    """Money due out / in within `days`, per currency (open cheques + installment steps)."""
    today = timezone.localdate()
    horizon = today + timedelta(days=days)
    out: dict[str, dict] = {}

    def bucket(ccy: str) -> dict:
        return out.setdefault(ccy, {"payable": ZERO, "receivable": ZERO})

    for c in Cheque.objects.filter(user=user, status__in=OPEN_STATUSES, due_date__lte=horizon, linked_transaction__isnull=True):
        side = "payable" if c.direction == Cheque.Direction.PAYABLE else "receivable"
        bucket(c.currency)[side] += c.amount
    for plan in InstallmentPlan.objects.filter(user=user, paid_count__lt=F("count")):
        side = "payable" if plan.direction == InstallmentPlan.Direction.PAYABLE else "receivable"
        step = plan.paid_count + 1
        while step <= plan.count and due_date_for_step(plan, step) <= horizon:
            bucket(plan.currency)[side] += plan.installment_amount
            step += 1
    return {ccy: {k: str(v) for k, v in vals.items()} for ccy, vals in sorted(out.items())}


def payables_schedule(*, user, days: int = OBLIGATION_HORIZON_DAYS, limit: int = 20) -> list[dict]:
    """Outgoing payments due within `days`, earliest first — the basis for payment prioritisation."""
    return dues_schedule(user=user, direction=Cheque.Direction.PAYABLE, days=days, limit=limit)


def dues_schedule(*, user, direction: str, days: int = OBLIGATION_HORIZON_DAYS, limit: int = 20) -> list[dict]:
    """Unlinked cheques and open installment steps due within `days` in one direction, earliest first."""
    today = timezone.localdate()
    horizon = today + timedelta(days=days)
    items: list[dict] = []
    cheques = Cheque.objects.filter(
        user=user,
        status__in=OPEN_STATUSES,
        direction=direction,
        due_date__lte=horizon,
        linked_transaction__isnull=True,
    )
    for c in cheques:
        items.append(
            {"kind": "cheque", "id": c.id, "label": c.party or f"#{c.id}", "amount": str(c.amount), "currency": c.currency, "due_date": c.due_date.isoformat()}
        )
    for plan in InstallmentPlan.objects.filter(user=user, paid_count__lt=F("count"), direction=direction):
        step = plan.paid_count + 1
        while step <= plan.count and (due := due_date_for_step(plan, step)) <= horizon:
            items.append(
                {
                    "kind": "installment",
                    "id": plan.id,
                    "label": plan.title,
                    "amount": str(plan.installment_amount),
                    "currency": plan.currency,
                    "due_date": due.isoformat(),
                    "step": step,
                }
            )
            step += 1
    items.sort(key=lambda i: (i["due_date"], i["kind"], i["id"]))
    return items[:limit]


def primary_currency(*, user, since) -> str:
    used = Counter(
        Transaction.objects.filter(
            user=user, occurred_on__gte=since, type__in=(TransactionType.INCOME, TransactionType.EXPENSE)
        ).values_list("currency", flat=True)
    )
    if used:
        return used.most_common(1)[0][0]
    tracked = Counter(
        AccountBook.objects.filter(user=user, is_archived=False).values_list("currency", flat=True)
    )
    if user.display_currency in tracked or not tracked:
        return user.display_currency
    return tracked.most_common(1)[0][0]


def hydrate_context(*, user, months: int = 2) -> dict:
    """`months` complete months before the current one, plus the current month-to-date."""
    months = max(1, min(int(months or 2), 12))
    today = timezone.localdate()
    window_start = today.replace(day=1)
    for _ in range(months):
        window_start = (window_start - timedelta(days=1)).replace(day=1)
    primary = primary_currency(user=user, since=window_start)

    month_rows = []
    for delta in range(-months, 1):
        y, m = shift_month(today.year, today.month, delta)
        by_ccy = totals_by_currency(user=user, year=y, month=m)
        primary_totals = by_ccy.get(primary, {"income": "0.00", "expense": "0.00", "net": "0.00", "count": 0})
        expense_total = Decimal(primary_totals["expense"])
        month_rows.append(
            {
                "year": y,
                "month": m,
                "partial": delta == 0,
                "by_currency": by_ccy,
                # primary-currency shortcuts (backward compatible keys)
                "income_total": primary_totals["income"],
                "expense_total": primary_totals["expense"],
                "net": primary_totals["net"],
                "breakdown": category_breakdown(
                    user=user, year=y, month=m, kind="expense", currency=primary, total=expense_total
                )[:8],
            }
        )

    balances = cash_balances(user=user)
    bal_by_ccy: dict[str, Decimal] = {}
    for b in balances:
        if b["track_balance"]:
            bal_by_ccy[b["currency"]] = bal_by_ccy.get(b["currency"], ZERO) + Decimal(b["balance"])

    installments = open_installments(user=user)
    fixed_by_ccy: dict[str, Decimal] = {}
    for p in installments:
        if p["direction"] == InstallmentPlan.Direction.PAYABLE:
            fixed_by_ccy[p["currency"]] = fixed_by_ccy.get(p["currency"], ZERO) + Decimal(p["monthly_equivalent"])

    return {
        "as_of": today.isoformat(),
        "primary_currency": primary,
        "months": month_rows,
        "budgets": budget_services.month_budget_progress(user=user, year=today.year, month=today.month),
        "balances": balances,
        "balances_by_currency": {k: str(v) for k, v in sorted(bal_by_ccy.items())},
        "open_installments": installments,
        "upcoming_cheques": upcoming_cheques(user=user),
        "overdue_cheques": overdue_cheques(user=user),
        "obligations_30d": obligations_window(user=user),
        "payables_30d": payables_schedule(user=user),
        "fixed_monthly_by_currency": {k: str(v) for k, v in sorted(fixed_by_ccy.items())},
        "fixed_monthly_installments": str(fixed_by_ccy.get(primary, ZERO)),
        "recent_txn_count_62d": Transaction.objects.filter(user=user, occurred_on__gte=today - timedelta(days=62)).count(),
        "days_in_month": monthrange(today.year, today.month)[1],
        "day_of_month": today.day,
    }
