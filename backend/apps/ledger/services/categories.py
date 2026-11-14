from apps.ledger.models import Category
from apps.utils.exceptions import AppError, ResourceNotFoundError


def get_user_category(*, user, category_id: int) -> Category:
    try:
        return Category.objects.get(id=category_id, user=user)
    except Category.DoesNotExist as exc:
        raise ResourceNotFoundError(detail="Category not found.") from exc


def create_category(*, user, kind: str, name: str, parent_id: int | None = None, **extra) -> Category:
    parent = None
    if parent_id:
        parent = get_user_category(user=user, category_id=parent_id)
        if parent.parent_id is not None:
            raise AppError("Only two category levels are supported.")
        if parent.kind != kind:
            raise AppError("Subcategory kind must match parent.")
    return Category.objects.create(user=user, kind=kind, name=name, parent=parent, **extra)


def update_category(*, user, category_id: int, **fields) -> Category:
    cat = get_user_category(user=user, category_id=category_id)
    for key, value in fields.items():
        if value is not None and hasattr(cat, key) and key not in ("user", "parent"):
            setattr(cat, key, value)
    cat.save()
    return cat


def delete_category(*, user, category_id: int) -> None:
    cat = get_user_category(user=user, category_id=category_id)
    cat.delete()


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


def seed_default_categories(*, user) -> None:
    if Category.objects.filter(user=user).exists():
        return
    for name, children in DEFAULT_EXPENSE:
        parent = Category.objects.create(user=user, kind="expense", name=name)
        for (child_name,) in children:
            Category.objects.create(user=user, kind="expense", name=child_name, parent=parent)
    for name, children in DEFAULT_INCOME:
        parent = Category.objects.create(user=user, kind="income", name=name)
        for item in children:
            Category.objects.create(user=user, kind="income", name=item[0], parent=parent)
