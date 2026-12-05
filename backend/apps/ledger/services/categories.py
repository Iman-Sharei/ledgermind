from actlog import log_event
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.ledger.models import Category, Transaction
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import AppError, ConflictError, ResourceNotFoundError

UPDATABLE_FIELDS = ("name", "icon", "color", "sort_order")


def get_user_category(*, user, category_id: int) -> Category:
    category = Category.objects.filter(id=category_id, user=user).first()
    if category is None:
        raise ResourceNotFoundError(detail="Category not found.", code=error_codes.CATEGORY_NOT_FOUND)
    return category


def list_categories(*, user, kind: str | None = None):
    qs = Category.objects.filter(user=user, parent__isnull=True).prefetch_related("children")
    if kind:
        qs = qs.filter(kind=kind)
    return qs


def _ensure_unique(*, user, kind: str, name: str, parent_id, exclude_id=None) -> None:
    qs = Category.objects.filter(user=user, kind=kind, name__iexact=name, parent_id=parent_id)
    if exclude_id:
        qs = qs.exclude(id=exclude_id)
    if qs.exists():
        raise ConflictError(detail="A category with this name already exists here.", code=error_codes.CATEGORY_EXISTS)


def create_category(*, user, kind: str, name: str, parent_id: int | None = None, **extra) -> Category:
    name = (name or "").strip()
    if not name:
        raise AppError("Category name is required.", code=error_codes.VALIDATION_ERROR)
    parent = None
    if parent_id:
        parent = get_user_category(user=user, category_id=parent_id)
        if parent.parent_id is not None:
            raise AppError("Only two category levels are supported.", code=error_codes.CATEGORY_DEPTH_EXCEEDED)
        if parent.kind != kind:
            raise AppError("Subcategory kind must match parent.", code=error_codes.CATEGORY_KIND_MISMATCH)
    _ensure_unique(user=user, kind=kind, name=name, parent_id=parent.id if parent else None)
    extra = {k: v for k, v in extra.items() if k in UPDATABLE_FIELDS}
    try:
        with transaction.atomic():
            category = Category.objects.create(user=user, kind=kind, name=name, parent=parent, **extra)
    except IntegrityError as exc:
        raise ConflictError(detail="A category with this name already exists here.", code=error_codes.CATEGORY_EXISTS) from exc
    log_event(audit_constants.LEDGER_CATEGORY_CREATED, user=user, metadata={"category_id": category.id})
    return category


@transaction.atomic
def file_under_subcategory(*, user, parent_id: int, name: str, transaction_ids: list[int]) -> tuple[Category, int]:
    """
    Create (or reuse, case-insensitively) the subcategory `name` of a top-level category and move the listed
    transactions that are still filed straight under that parent into it. Returns (subcategory, moved count).
    """
    parent = get_user_category(user=user, category_id=parent_id)
    name = (name or "").strip()
    child = Category.objects.filter(user=user, kind=parent.kind, parent=parent, name__iexact=name).first() if name else None
    if child is None:
        child = create_category(user=user, kind=parent.kind, name=name, parent_id=parent.id)  # validates name + depth
    moved = Transaction.objects.filter(user=user, id__in=transaction_ids, category=parent).update(
        category=child, updated_at=timezone.now()
    )
    log_event(
        audit_constants.LEDGER_TXNS_RECATEGORIZED,
        user=user,
        metadata={"category_id": child.id, "parent_id": parent.id, "moved": moved},
    )
    return child, moved


def update_category(*, user, category_id: int, **fields) -> Category:
    """Rename / restyle. kind and parent are immutable (existing transactions depend on them)."""
    category = get_user_category(user=user, category_id=category_id)
    changed = []
    for key, value in fields.items():
        if key not in UPDATABLE_FIELDS or value is None:
            continue
        if key == "name":
            value = value.strip()
            if not value:
                raise AppError("Category name is required.", code=error_codes.VALIDATION_ERROR)
            _ensure_unique(user=user, kind=category.kind, name=value, parent_id=category.parent_id, exclude_id=category.id)
        if getattr(category, key) != value:
            setattr(category, key, value)
            changed.append(key)
    if changed:
        try:
            with transaction.atomic():
                category.save(update_fields=[*changed, "updated_at"])
        except IntegrityError as exc:
            raise ConflictError(detail="A category with this name already exists here.", code=error_codes.CATEGORY_EXISTS) from exc
        log_event(
            audit_constants.LEDGER_CATEGORY_UPDATED,
            user=user,
            metadata={"category_id": category.id, "fields": changed},
        )
    return category


def delete_category(*, user, category_id: int) -> None:
    """Children cascade; transactions keep their amount but lose the category (SET_NULL); budgets cascade."""
    category = get_user_category(user=user, category_id=category_id)
    child_count = category.children.count()
    category_pk = category.id
    category.delete()
    log_event(
        audit_constants.LEDGER_CATEGORY_DELETED,
        user=user,
        metadata={"category_id": category_pk, "children": child_count},
    )


DEFAULT_EXPENSE = [
    ("Food & Dining", [("Café",), ("Groceries",), ("Restaurants",)]),
    ("Transport", [("Taxi",), ("Fuel",), ("Transit",)]),
    ("Housing", [("Rent",), ("Utilities",)]),
    ("Leisure", [("Subscriptions",), ("Entertainment",)]),
]

DEFAULT_INCOME = [
    ("Salary", []),
    ("Freelance", []),
    ("Transfers in", []),
    ("Other income", []),
]


@transaction.atomic
def seed_default_categories(*, user) -> bool:
    """Idempotent: only seeds a user with no categories. Returns True when it created rows."""
    if Category.objects.filter(user=user).exists():
        return False
    for kind, tree in (("expense", DEFAULT_EXPENSE), ("income", DEFAULT_INCOME)):
        for name, children in tree:
            parent = Category.objects.create(user=user, kind=kind, name=name)
            for (child_name,) in children:
                Category.objects.create(user=user, kind=kind, name=child_name, parent=parent)
    log_event(audit_constants.LEDGER_CATEGORIES_SEEDED, user=user, metadata={})
    return True
