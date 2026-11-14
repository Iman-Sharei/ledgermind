from calendar import monthrange
from datetime import date
from decimal import Decimal

from django.db.models import Sum

from apps.ledger.models import Category, Transaction, TransactionType


def _month_sum(*, user, year: int, month: int, txn_type: str) -> Decimal:
    return (
        Transaction.objects.filter(
            user=user,
            type=txn_type,
            occurred_on__year=year,
            occurred_on__month=month,
        ).aggregate(total=Sum("amount"))["total"]
        or Decimal("0")
    )


def month_report(*, user, year: int, month: int, kind: str = "expense") -> dict:
    txn_type = TransactionType.EXPENSE if kind == "expense" else TransactionType.INCOME
    total = _month_sum(user=user, year=year, month=month, txn_type=txn_type)
    income = _month_sum(user=user, year=year, month=month, txn_type=TransactionType.INCOME)
    expense = _month_sum(user=user, year=year, month=month, txn_type=TransactionType.EXPENSE)
    prev_month = month - 1 or 12
    prev_year = year if month > 1 else year - 1
    prev_total = _month_sum(user=user, year=prev_year, month=prev_month, txn_type=txn_type)
    count = Transaction.objects.filter(
        user=user, occurred_on__year=year, occurred_on__month=month
    ).count()
    days = monthrange(year, month)[1]
    today = date.today()
    elapsed = days if (year, month) != (today.year, today.month) else max(today.day, 1)

    # Category breakdown (parents)
    parents = Category.objects.filter(user=user, kind=kind, parent__isnull=True)
    breakdown = []
    for p in parents:
        child_ids = list(p.children.values_list("id", flat=True))
        ids = [p.id, *child_ids]
        amt = (
            Transaction.objects.filter(
                user=user,
                type=txn_type,
                occurred_on__year=year,
                occurred_on__month=month,
                category_id__in=ids,
            ).aggregate(total=Sum("amount"))["total"]
            or Decimal("0")
        )
        if amt:
            breakdown.append(
                {
                    "category_id": p.id,
                    "name": p.name,
                    "amount": str(amt),
                    "percent": float(amt / total * 100) if total else 0,
                }
            )
    breakdown.sort(key=lambda x: Decimal(x["amount"]), reverse=True)

    compare = []
    for i in range(2, -1, -1):
        m = month - i
        y = year
        while m <= 0:
            m += 12
            y -= 1
        compare.append(
            {
                "year": y,
                "month": m,
                "total": str(_month_sum(user=user, year=y, month=m, txn_type=txn_type)),
            }
        )

    return {
        "year": year,
        "month": month,
        "kind": kind,
        "total": str(total),
        "income_total": str(income),
        "expense_total": str(expense),
        "net": str(income - expense),
        "diff_vs_prev": str(total - prev_total),
        "transaction_count": count,
        "daily_average": str((total / elapsed).quantize(Decimal("0.01"))),
        "breakdown": breakdown,
        "compare_months": compare,
    }


def category_drill(*, user, category_id: int, year: int, month: int) -> dict:
    cat = Category.objects.get(id=category_id, user=user)
    ids = [cat.id, *cat.children.values_list("id", flat=True)]
    txns = Transaction.objects.filter(
        user=user,
        occurred_on__year=year,
        occurred_on__month=month,
        category_id__in=ids,
    )
    total = txns.aggregate(total=Sum("amount"))["total"] or Decimal("0")
    return {
        "category_id": cat.id,
        "name": cat.name,
        "total": str(total),
        "transactions": [
            {
                "id": t.id,
                "amount": str(t.amount),
                "title": t.title,
                "occurred_on": t.occurred_on.isoformat(),
                "category_id": t.category_id,
            }
            for t in txns
        ],
    }
