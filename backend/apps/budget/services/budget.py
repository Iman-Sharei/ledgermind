from decimal import Decimal

from django.db.models import Sum

from apps.budget.models import BudgetLimit
from apps.ledger.models import AccountBook, Transaction, TransactionType
from apps.ledger.services.categories import get_user_category
from apps.utils.exceptions import AppError, ResourceNotFoundError


def upsert_budget(
    *,
    user,
    category_id: int,
    year: int,
    month: int,
    limit_amount: Decimal,
    currency: str,
    account_id: int | None = None,
) -> BudgetLimit:
    if limit_amount <= 0:
        raise AppError("Budget limit must be positive.")
    category = get_user_category(user=user, category_id=category_id)
    account = None
    if account_id is not None:
        try:
            account = AccountBook.objects.get(id=account_id, user=user, is_archived=False)
        except AccountBook.DoesNotExist as exc:
            raise ResourceNotFoundError(detail="Account not found.") from exc
    obj, _ = BudgetLimit.objects.update_or_create(
        user=user,
        category=category,
        account=account,
        year=year,
        month=month,
        defaults={"limit_amount": limit_amount, "currency": currency},
    )
    return obj


def month_budget_progress(*, user, year: int, month: int) -> list[dict]:
    budgets = BudgetLimit.objects.filter(user=user, year=year, month=month).select_related("category", "account")
    result = []
    for b in budgets:
        child_ids = list(b.category.children.values_list("id", flat=True))
        qs = Transaction.objects.filter(
            user=user,
            type=TransactionType.EXPENSE,
            occurred_on__year=year,
            occurred_on__month=month,
            category_id__in=[b.category_id, *child_ids],
        )
        if b.account_id:
            qs = qs.filter(account_id=b.account_id)
        spent = (qs.aggregate(total=Sum("amount"))["total"] or Decimal("0")).quantize(Decimal("0.01"))
        limit = b.limit_amount.quantize(Decimal("0.01"))
        remaining = (limit - spent).quantize(Decimal("0.01"))
        progress = float((spent / limit).quantize(Decimal("0.0001"))) if limit else 0.0
        result.append(
            {
                "id": b.id,
                "category_id": b.category_id,
                "category_name": b.category.name,
                "account_id": b.account_id,
                "account_name": b.account.name if b.account_id else None,
                "limit_amount": str(limit),
                "spent": str(spent),
                "remaining": str(remaining),
                "currency": b.currency,
                "progress": progress,
            }
        )
    return result
