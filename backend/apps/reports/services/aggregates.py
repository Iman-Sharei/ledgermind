"""
Report aggregates. Amounts are NEVER summed across currencies: every total is for one `currency`
(explicit, the filtered account's, or resolved from the user's activity), plus a per-currency table.

Filters (Poolaki's report filter): an optional account, and a calendar month or a date range of up to
MAX_RANGE_DAYS. Only income and expense count as P&L — opening balances, transfers and party moves don't.
"""

from __future__ import annotations

from calendar import monthrange
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, Sum
from django.utils import timezone

from apps.ledger.models import AccountBook, Category, Transaction, TransactionType
from apps.utils import error_codes
from apps.utils.exceptions import AppError, ResourceNotFoundError
from apps.utils.money import q2

ZERO = Decimal("0.00")
PL_TYPES = (TransactionType.INCOME, TransactionType.EXPENSE)
MAX_RANGE_DAYS = 366


def shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    idx = year * 12 + (month - 1) + delta
    return idx // 12, idx % 12 + 1


def month_bounds(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


def _owned_account(*, user, account_id: int | None) -> AccountBook | None:
    if account_id is None:
        return None
    account = AccountBook.objects.filter(id=account_id, user=user).first()
    if account is None:
        raise ResourceNotFoundError(detail="Account not found.", code=error_codes.ACCOUNT_NOT_FOUND)
    return account


def _period_qs(*, user, start: date, end: date, account_id: int | None = None):
    qs = Transaction.objects.filter(user=user, occurred_on__gte=start, occurred_on__lte=end)
    return qs.filter(account_id=account_id) if account_id else qs


def _month_qs(*, user, year: int, month: int, account_id: int | None = None):
    start, end = month_bounds(year, month)
    return _period_qs(user=user, start=start, end=end, account_id=account_id)


def _resolve_currency(qs, *, user, requested: str | None, account: AccountBook | None) -> str:
    """Explicit choice wins; then the filtered account's currency; then the display currency if used
    (or nothing is used); else the busiest currency."""
    if requested:
        return requested
    if account is not None:
        return account.currency
    used = Counter(qs.filter(type__in=PL_TYPES).values_list("currency", flat=True))
    if not used or user.display_currency in used:
        return user.display_currency
    return used.most_common(1)[0][0]


def resolve_report_currency(*, user, year: int, month: int, requested: str | None = None, account_id: int | None = None) -> str:
    account = _owned_account(user=user, account_id=account_id)
    qs = _month_qs(user=user, year=year, month=month, account_id=account_id)
    return _resolve_currency(qs, user=user, requested=requested, account=account)


def _totals_by_currency(qs) -> dict[str, dict]:
    rows = qs.filter(type__in=PL_TYPES).values("currency", "type").annotate(total=Sum("amount"), n=Count("id"))
    out: dict[str, dict] = {}
    for r in rows:
        bucket = out.setdefault(r["currency"], {"income": ZERO, "expense": ZERO, "count": 0})
        bucket[r["type"]] = q2(r["total"])
        bucket["count"] += r["n"]
    return {
        ccy: {"income": str(v["income"]), "expense": str(v["expense"]), "net": str(v["income"] - v["expense"]), "count": v["count"]}
        for ccy, v in sorted(out.items())
    }


def totals_by_currency(*, user, year: int, month: int, account_id: int | None = None) -> dict[str, dict]:
    return _totals_by_currency(_month_qs(user=user, year=year, month=month, account_id=account_id))


def _sum(qs) -> Decimal:
    return q2(qs.aggregate(total=Sum("amount"))["total"])


def _txn_type(kind: str) -> str:
    return TransactionType.INCOME if kind == "income" else TransactionType.EXPENSE


def _breakdown(qs, *, user, kind: str, currency: str, total: Decimal) -> list[dict]:
    """Roll subcategory money up into its parent; uncategorized money gets its own bucket."""
    rows = qs.filter(type=_txn_type(kind), currency=currency).values("category_id").annotate(total=Sum("amount"))
    parent_of = dict(Category.objects.filter(user=user).values_list("id", "parent_id"))
    names = dict(Category.objects.filter(user=user, parent__isnull=True).values_list("id", "name"))
    rolled: dict[int | None, Decimal] = {}
    for r in rows:
        cid = r["category_id"]
        root = (parent_of.get(cid) or cid) if cid is not None else None
        rolled[root] = rolled.get(root, ZERO) + q2(r["total"])
    breakdown = [
        {
            "category_id": cid,
            "name": names.get(cid, "Uncategorized") if cid is not None else "Uncategorized",
            "amount": str(amt),
            "percent": round(float(amt / total * 100), 2) if total else 0,
        }
        for cid, amt in rolled.items()
        if amt
    ]
    breakdown.sort(key=lambda x: Decimal(x["amount"]), reverse=True)
    return breakdown


def category_breakdown(*, user, year: int, month: int, kind: str, currency: str, total: Decimal, account_id: int | None = None) -> list[dict]:
    qs = _month_qs(user=user, year=year, month=month, account_id=account_id)
    return _breakdown(qs, user=user, kind=kind, currency=currency, total=total)


def _pl_numbers(qs, *, kind: str, currency: str) -> dict:
    """Totals of one population (period × account × currency) — shared by month and range reports."""
    in_ccy = qs.filter(currency=currency)
    income = _sum(in_ccy.filter(type=TransactionType.INCOME))
    expense = _sum(in_ccy.filter(type=TransactionType.EXPENSE))
    pl = in_ccy.filter(type__in=PL_TYPES)
    by_day = {
        row["occurred_on"]: q2(row["total"])
        for row in pl.filter(type=_txn_type(kind)).values("occurred_on").annotate(total=Sum("amount"))
    }
    return {"income": income, "expense": expense, "total": expense if kind == "expense" else income, "count": pl.count(), "by_day": by_day}


def month_report(*, user, year: int, month: int, kind: str = "expense", currency: str | None = None, account_id: int | None = None) -> dict:
    kind = "income" if kind == "income" else "expense"
    account = _owned_account(user=user, account_id=account_id)
    qs = _month_qs(user=user, year=year, month=month, account_id=account_id)
    currency = _resolve_currency(qs, user=user, requested=currency, account=account)
    n = _pl_numbers(qs, kind=kind, currency=currency)

    def month_total(y: int, m: int) -> Decimal:
        return _sum(_month_qs(user=user, year=y, month=m, account_id=account_id).filter(type=_txn_type(kind), currency=currency))

    days = monthrange(year, month)[1]
    today = timezone.localdate()
    elapsed = today.day if (year, month) == (today.year, today.month) else days
    prev_total = month_total(*shift_month(year, month, -1))
    compare = []
    for delta in (-2, -1, 0):
        y, m = shift_month(year, month, delta)
        compare.append({"year": y, "month": m, "total": str(month_total(y, m))})
    return {
        "year": year,
        "month": month,
        "kind": kind,
        "currency": currency,
        "account_id": account_id,
        "total": str(n["total"]),
        "income_total": str(n["income"]),
        "expense_total": str(n["expense"]),
        "net": str(n["income"] - n["expense"]),
        "diff_vs_prev": str(n["total"] - prev_total),
        "transaction_count": n["count"],
        "daily": [{"day": d, "total": str(n["by_day"].get(date(year, month, d), ZERO))} for d in range(1, days + 1)],
        "daily_average": str((n["total"] / max(elapsed, 1)).quantize(Decimal("0.01"))),
        "breakdown": _breakdown(qs, user=user, kind=kind, currency=currency, total=n["total"]),
        "compare_months": compare,
        "totals_by_currency": _totals_by_currency(qs),
    }


def period_report(
    *, user, date_from: date, date_to: date, kind: str = "expense", currency: str | None = None, account_id: int | None = None
) -> dict:
    """Any range up to MAX_RANGE_DAYS: totals, per-day series, breakdown and the previous equal period."""
    if date_from > date_to:
        raise AppError("date_from must be on or before date_to.", code=error_codes.REPORT_RANGE_INVALID)
    days = (date_to - date_from).days + 1
    if days > MAX_RANGE_DAYS:
        raise AppError(f"A range report covers at most {MAX_RANGE_DAYS} days.", code=error_codes.REPORT_RANGE_INVALID)
    kind = "income" if kind == "income" else "expense"
    account = _owned_account(user=user, account_id=account_id)
    qs = _period_qs(user=user, start=date_from, end=date_to, account_id=account_id)
    currency = _resolve_currency(qs, user=user, requested=currency, account=account)
    n = _pl_numbers(qs, kind=kind, currency=currency)
    prev_end = date_from - timedelta(days=1)
    prev_start = prev_end - timedelta(days=days - 1)
    prev_total = _sum(_period_qs(user=user, start=prev_start, end=prev_end, account_id=account_id).filter(type=_txn_type(kind), currency=currency))
    today = timezone.localdate()
    elapsed = (min(today, date_to) - date_from).days + 1 if date_from <= today else days
    return {
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "days": days,
        "kind": kind,
        "currency": currency,
        "account_id": account_id,
        "total": str(n["total"]),
        "income_total": str(n["income"]),
        "expense_total": str(n["expense"]),
        "net": str(n["income"] - n["expense"]),
        "previous_period": {"date_from": prev_start.isoformat(), "date_to": prev_end.isoformat(), "total": str(prev_total)},
        "diff_vs_prev": str(n["total"] - prev_total),
        "transaction_count": n["count"],
        "daily": [
            {"date": (date_from + timedelta(days=i)).isoformat(), "total": str(n["by_day"].get(date_from + timedelta(days=i), ZERO))}
            for i in range(days)
        ],
        "daily_average": str((n["total"] / max(elapsed, 1)).quantize(Decimal("0.01"))),
        "breakdown": _breakdown(qs, user=user, kind=kind, currency=currency, total=n["total"]),
        "totals_by_currency": _totals_by_currency(qs),
    }


def category_drill(
    *, user, category_id: int, year: int, month: int, currency: str | None = None, account_id: int | None = None
) -> dict:
    """A category (and its children) in a month: transactions, per-day groups and the last 3 months."""
    cat = Category.objects.filter(id=category_id, user=user).first()
    if cat is None:
        raise ResourceNotFoundError(detail="Category not found.", code=error_codes.CATEGORY_NOT_FOUND)
    ids = [cat.id, *cat.children.values_list("id", flat=True)]
    currency = resolve_report_currency(user=user, year=year, month=month, requested=currency, account_id=account_id)

    def month_txns(y: int, m: int):
        return _month_qs(user=user, year=y, month=m, account_id=account_id).filter(category_id__in=ids, currency=currency)

    txns = list(month_txns(year, month).order_by("-occurred_on", "-id"))
    by_day: dict[date, dict] = {}
    for t in txns:
        group = by_day.setdefault(t.occurred_on, {"date": t.occurred_on.isoformat(), "total": ZERO, "count": 0})
        group["total"] += t.amount
        group["count"] += 1
    compare = []
    for delta in (-2, -1, 0):
        y, m = shift_month(year, month, delta)
        compare.append({"year": y, "month": m, "total": str(_sum(month_txns(y, m)))})
    return {
        "category_id": cat.id,
        "name": cat.name,
        "kind": cat.kind,
        "currency": currency,
        "account_id": account_id,
        "total": str(q2(sum((t.amount for t in txns), ZERO))),
        "transactions": [
            {
                "id": t.id,
                "amount": str(t.amount),
                "currency": t.currency,
                "title": t.title,
                "occurred_on": t.occurred_on.isoformat(),
                "category_id": t.category_id,
            }
            for t in txns
        ],
        "by_day": [{**g, "total": str(q2(g["total"]))} for g in by_day.values()],
        "compare_months": compare,
    }
