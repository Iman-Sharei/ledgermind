from __future__ import annotations

from decimal import Decimal

from actlog import log_event
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.budget.models import BudgetLimit
from apps.ledger.models import AccountBook, CategoryKind, Currency, Transaction, TransactionType
from apps.ledger.services.categories import get_user_category
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import AppError, ResourceNotFoundError
from apps.utils.money import positive_money, q2


def upsert_budget(
    *,
    user,
    category_id: int,
    year: int,
    month: int,
    limit_amount,
    currency: str,
    account_id: int | None = None,
) -> BudgetLimit:
    limit_amount = positive_money(limit_amount, label="Budget limit")
    if not (1 <= int(month) <= 12) or not (2000 <= int(year) <= 2100):
        raise AppError("Invalid budget period.", code=error_codes.VALIDATION_ERROR)
    if currency not in Currency.values:
        raise AppError("Unsupported currency.", code=error_codes.VALIDATION_ERROR)
    category = get_user_category(user=user, category_id=category_id)
    if category.kind != CategoryKind.EXPENSE:
        raise AppError("Budgets apply to expense categories only.", code=error_codes.BUDGET_CATEGORY_NOT_EXPENSE)
    account = None
    if account_id is not None:
        account = AccountBook.objects.filter(id=account_id, user=user, is_archived=False).first()
        if account is None:
            raise ResourceNotFoundError(detail="Account not found.", code=error_codes.ACCOUNT_NOT_FOUND)
        if account.currency != currency:
            raise AppError("Budget currency must match the account currency.", code=error_codes.CURRENCY_MISMATCH)
    try:
        with transaction.atomic():
            obj, created = BudgetLimit.objects.update_or_create(
                user=user,
                category=category,
                account=account,
                year=int(year),
                month=int(month),
                defaults={"limit_amount": limit_amount, "currency": currency},
            )
    except IntegrityError:  # concurrent upsert of the same slot: the other writer won, update it
        obj = BudgetLimit.objects.get(user=user, category=category, account=account, year=int(year), month=int(month))
        obj.limit_amount, obj.currency, created = limit_amount, currency, False
        obj.save(update_fields=["limit_amount", "currency", "updated_at"])
    log_event(
        audit_constants.BUDGET_LIMIT_UPSERTED,
        user=user,
        metadata={"budget_id": obj.id, "created": created, "year": obj.year, "month": obj.month},
    )
    return obj


def delete_budget(*, user, budget_id: int) -> None:
    budget = BudgetLimit.objects.filter(id=budget_id, user=user).first()
    if budget is None:
        raise ResourceNotFoundError(detail="Budget not found.", code=error_codes.BUDGET_NOT_FOUND)
    bid = budget.id
    budget.delete()
    log_event(audit_constants.BUDGET_LIMIT_DELETED, user=user, metadata={"budget_id": bid})


def _spent(*, user, budget: BudgetLimit, category_ids: list[int] | None = None) -> Decimal:
    """Expenses counted against a budget: its category + children, its currency (and account, when scoped)."""
    if category_ids is None:
        category_ids = [budget.category_id, *budget.category.children.values_list("id", flat=True)]
    qs = Transaction.objects.filter(
        user=user,
        type=TransactionType.EXPENSE,
        currency=budget.currency,
        occurred_on__year=budget.year,
        occurred_on__month=budget.month,
        category_id__in=category_ids,
    )
    if budget.account_id:
        qs = qs.filter(account_id=budget.account_id)
    return q2(qs.aggregate(total=Sum("amount"))["total"])


@transaction.atomic
def shift_budget_limit(*, user, from_budget_id: int, to_budget_id: int, amount) -> tuple[BudgetLimit, BudgetLimit]:
    """Move unused limit between two budgets of the same month and currency; the month's total stays the same."""
    amount = positive_money(amount, label="Amount")
    if from_budget_id == to_budget_id:
        raise AppError("Pick two different budgets.", code=error_codes.BUDGET_SHIFT_INVALID)
    locked = {
        b.id: b
        for b in BudgetLimit.objects.select_for_update().select_related("category").filter(user=user, id__in=[from_budget_id, to_budget_id]).order_by("id")
    }
    source, target = locked.get(from_budget_id), locked.get(to_budget_id)
    if source is None or target is None:
        raise ResourceNotFoundError(detail="Budget not found.", code=error_codes.BUDGET_NOT_FOUND)
    if (source.year, source.month, source.currency) != (target.year, target.month, target.currency):
        raise AppError("Both budgets must be for the same month and currency.", code=error_codes.BUDGET_SHIFT_INVALID)
    remaining = source.limit_amount - amount
    if remaining <= 0 or remaining < _spent(user=user, budget=source):
        raise AppError("Only the unused part of a limit can be moved.", code=error_codes.BUDGET_SHIFT_EXCEEDS_UNUSED)
    source.limit_amount = remaining
    target.limit_amount += amount
    source.save(update_fields=["limit_amount", "updated_at"])
    target.save(update_fields=["limit_amount", "updated_at"])
    log_event(audit_constants.BUDGET_LIMIT_SHIFTED, user=user, metadata={"from_budget_id": source.id, "to_budget_id": target.id})
    return source, target


def _progress_row(b: BudgetLimit, spent: Decimal, *, elapsed_days: int, days_in_month: int) -> dict:
    limit = b.limit_amount.quantize(Decimal("0.01"))
    spent = spent.quantize(Decimal("0.01"))
    remaining = (limit - spent).quantize(Decimal("0.01"))
    progress = float((spent / limit).quantize(Decimal("0.0001"))) if limit else 0.0
    # Linear month-end projection; the agent uses it to warn before the limit is crossed.
    projected = (spent / Decimal(elapsed_days) * Decimal(days_in_month)).quantize(Decimal("0.01")) if elapsed_days else spent
    return {
        "id": b.id,
        "category_id": b.category_id,
        "category_name": b.category.name,
        "account_id": b.account_id,
        "account_name": b.account.name if b.account_id else None,
        "year": b.year,
        "month": b.month,
        "limit_amount": str(limit),
        "spent": str(spent),
        "remaining": str(remaining),
        "currency": b.currency,
        "progress": progress,
        "projected_spent": str(projected),
        "over_limit": spent > limit,
        "projected_over_limit": projected > limit,
    }


def month_budget_progress(*, user, year: int, month: int) -> list[dict]:
    """Spend counts only expenses in the budget's currency (and account, when scoped)."""
    import calendar

    budgets = list(
        BudgetLimit.objects.filter(user=user, year=year, month=month)
        .select_related("category", "account")
        .prefetch_related("category__children")
        .order_by("category__name", "id")
    )
    days_in_month = calendar.monthrange(year, month)[1]
    today = timezone.localdate()
    if (year, month) == (today.year, today.month):
        elapsed = today.day
    elif (year, month) < (today.year, today.month):
        elapsed = days_in_month
    else:
        elapsed = 0
    scopes = {b.id: {b.category_id, *(c.id for c in b.category.children.all())} for b in budgets}
    # one grouped query for every budget of the month (not one SUM per budget)
    totals = (
        list(
            Transaction.objects.filter(
                user=user,
                type=TransactionType.EXPENSE,
                occurred_on__year=year,
                occurred_on__month=month,
                category_id__in=set().union(*scopes.values()),
            )
            .values("category_id", "currency", "account_id")
            .annotate(total=Sum("amount"))
        )
        if budgets
        else []
    )
    result = []
    for b in budgets:
        spent = sum(
            (
                row["total"]
                for row in totals
                if row["category_id"] in scopes[b.id] and row["currency"] == b.currency and (not b.account_id or row["account_id"] == b.account_id)
            ),
            Decimal("0"),
        )
        result.append(_progress_row(b, q2(spent), elapsed_days=elapsed, days_in_month=days_in_month))
    return result
