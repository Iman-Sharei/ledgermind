"""Read-side ledger queries (filters live here, not in views)."""

from django.db.models import Q

from apps.ledger.models import AccountBook, Category, Transaction
from apps.utils import error_codes
from apps.utils.exceptions import ResourceNotFoundError


def recent_transactions(*, user, account_id: int | None = None, limit: int = 20):
    """Home list: newest first, optionally one account (incl. its transfers), like tapping its card in Poolaki."""
    if account_id is not None and not AccountBook.objects.filter(id=account_id, user=user).exists():
        raise ResourceNotFoundError(detail="Account not found.", code=error_codes.ACCOUNT_NOT_FOUND)
    return filter_transactions(user=user, filters={"account_id": account_id})[:limit]


def transactions_for(*, user):
    return Transaction.objects.filter(user=user).select_related(
        "account", "from_account", "to_account", "category", "party"
    )


def filter_transactions(*, user, filters: dict):
    qs = transactions_for(user=user)
    if filters.get("occurred_on"):
        qs = qs.filter(occurred_on=filters["occurred_on"])
    if filters.get("month"):
        year, month = (int(p) for p in filters["month"].split("-"))
        qs = qs.filter(occurred_on__year=year, occurred_on__month=month)
    if filters.get("date_from"):
        qs = qs.filter(occurred_on__gte=filters["date_from"])
    if filters.get("date_to"):
        qs = qs.filter(occurred_on__lte=filters["date_to"])
    if filters.get("account_id"):
        aid = filters["account_id"]
        qs = qs.filter(Q(account_id=aid) | Q(from_account_id=aid) | Q(to_account_id=aid))
    if filters.get("type"):
        qs = qs.filter(type=filters["type"])
    if filters.get("currency"):
        qs = qs.filter(currency=filters["currency"])
    if filters.get("category_id"):
        cid = filters["category_id"]
        child_ids = list(Category.objects.filter(user=user, parent_id=cid).values_list("id", flat=True))
        qs = qs.filter(category_id__in=[cid, *child_ids])
    if filters.get("party_id"):
        qs = qs.filter(party_id=filters["party_id"])
    if filters.get("source_type"):
        qs = qs.filter(source_type=filters["source_type"])
    if filters.get("q"):
        q = filters["q"]
        qs = qs.filter(
            Q(title__icontains=q) | Q(note__icontains=q) | Q(category__name__icontains=q) | Q(party__name__icontains=q)
        )
    return qs
