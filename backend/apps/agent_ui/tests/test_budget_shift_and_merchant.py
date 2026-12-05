from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.agent_ui.services.actions import validate_proposal
from apps.agent_ui.services.insights import detect_insights, refresh_insights
from apps.budget.models import BudgetLimit
from apps.budget.services.budget import shift_budget_limit, upsert_budget
from apps.ledger.models import Category, Transaction
from apps.ledger.services.categories import create_category, file_under_subcategory
from apps.ledger.services.transactions import create_expense_income
from apps.utils import error_codes
from apps.utils.exceptions import AppError, ResourceNotFoundError

TODAY = timezone.localdate()


def _budget(user, cat, limit, currency="AMD", when=TODAY):
    return upsert_budget(user=user, category_id=cat.id, year=when.year, month=when.month, limit_amount=Decimal(limit), currency=currency)


def _spend(user, acc, cat, amount, title=""):
    return create_expense_income(user=user, txn_type="expense", amount=Decimal(amount), account_id=acc.id, category_id=cat.id, occurred_on=TODAY, title=title)


@pytest.mark.django_db
def test_shift_moves_only_unused_limit_of_the_same_month_and_currency(user, other_user, make_account, category):
    acc = make_account(user, balance="100000")
    cafe, groceries, taxi, fuel = (category(n) for n in ("Café", "Groceries", "Taxi", "Fuel"))
    donor, target = _budget(user, cafe, "50000"), _budget(user, groceries, "20000")
    _spend(user, acc, cafe, "10000")

    source, dest = shift_budget_limit(user=user, from_budget_id=donor.id, to_budget_id=target.id, amount="15000")
    assert (source.limit_amount, dest.limit_amount) == (Decimal("35000.00"), Decimal("35000.00"))

    with pytest.raises(AppError) as exc:  # 35000 limit − 10000 already spent = 25000 unused
        shift_budget_limit(user=user, from_budget_id=donor.id, to_budget_id=target.id, amount="25001")
    assert exc.value.code == error_codes.BUDGET_SHIFT_EXCEEDS_UNUSED

    usd = _budget(user, taxi, "100", currency="USD")
    later = _budget(user, fuel, "5000", when=TODAY.replace(day=28) + timedelta(days=5))
    for other in (usd, later, donor):  # other currency, other month, itself
        with pytest.raises(AppError) as exc:
            shift_budget_limit(user=user, from_budget_id=donor.id, to_budget_id=other.id, amount="1000")
        assert exc.value.code == error_codes.BUDGET_SHIFT_INVALID

    theirs = _budget(other_user, category("Groceries", owner=other_user), "9000")
    with pytest.raises(ResourceNotFoundError):
        shift_budget_limit(user=user, from_budget_id=theirs.id, to_budget_id=target.id, amount="1000")
    assert BudgetLimit.objects.get(id=theirs.id).limit_amount == Decimal("9000.00")
    assert BudgetLimit.objects.get(id=donor.id).limit_amount == Decimal("35000.00")


@pytest.mark.django_db
def test_over_budget_insight_offers_moving_spare_limit(api, user, make_account, category, agent_on):
    acc = make_account(user, balance="100000")
    cafe, groceries = category("Café"), category("Groceries")
    donor, target = _budget(user, cafe, "50000"), _budget(user, groceries, "20000")
    _spend(user, acc, groceries, "26000")

    [s] = [x for x in refresh_insights(user=user, locale="en") if x.insight_key.startswith("budget_over")]
    types = [a["type"] for a in s.proposed_actions]
    assert types == ["open_category_drill", "upsert_budget_limit", "shift_budget_limit"]
    shift = s.proposed_actions[2]
    amount = Decimal(shift["payload"]["amount"])
    assert (shift["payload"]["from_budget_id"], shift["payload"]["to_budget_id"]) == (donor.id, target.id)
    assert Decimal("0") < amount <= Decimal("25000")  # never more than half of the donor's limit
    assert shift["label"] == f"Move {amount} AMD from Café"

    res = api.post(f"/api/agent/suggestions/{s.id}/confirm/", {"action_indexes": [2]}, format="json")
    assert res.status_code == 200, res.content
    assert BudgetLimit.objects.get(id=donor.id).limit_amount == Decimal("50000") - amount
    assert BudgetLimit.objects.get(id=target.id).limit_amount == Decimal("20000") + amount


@pytest.mark.django_db
def test_no_shift_without_a_donor_in_the_same_currency(user, make_account, category, agent_on):
    acc = make_account(user, balance="100000")
    _budget(user, category("Café"), "500", currency="USD")
    _budget(user, category("Groceries"), "20000")
    _spend(user, acc, category("Groceries"), "26000")
    insight = {i["kind"]: i for i in detect_insights(user=user, locale="en")}["budget_over"]
    assert "shift_budget_limit" not in [a["type"] for a in insight["actions"]]


@pytest.mark.django_db
def test_frequent_merchant_is_filed_under_the_matching_existing_subcategory(api, user, make_account, category, agent_on):
    acc = make_account(user, balance="10000")
    transport, taxi = category("Transport"), category("Taxi")
    rides = [_spend(user, acc, transport, "700", title=t) for t in ("Yandex Go", "yandex go", "Yandex Go")]
    _spend(user, acc, transport, "50", title="Transport")  # named like its category: ignored
    categories_before = Category.objects.filter(user=user).count()

    [s] = [x for x in refresh_insights(user=user, locale="en") if x.insight_key.startswith("merchant_subcategory")]
    assert s.response_json["summary"] == "You recorded “Yandex Go” 3 times straight under Transport. File them under Taxi?"
    [action] = s.proposed_actions
    assert action["type"] == "create_subcategory"
    assert action["payload"] == {"parent_id": transport.id, "name": "Taxi", "transaction_ids": [r.id for r in reversed(rides)]}

    assert api.post(f"/api/agent/suggestions/{s.id}/confirm/", {}, format="json").status_code == 200
    assert set(Transaction.objects.filter(id__in=[r.id for r in rides]).values_list("category_id", flat=True)) == {taxi.id}
    assert Category.objects.filter(user=user).count() == categories_before  # reused, nothing created
    assert not [x for x in refresh_insights(user=user, locale="en") if x.insight_key.startswith("merchant_subcategory")]


@pytest.mark.django_db
def test_frequent_merchant_gets_a_new_subcategory(api, user, make_account, category, agent_on):
    acc = make_account(user, balance="10000")
    clothes = create_category(user=user, kind="expense", name="Clothes")
    zara = [_spend(user, acc, clothes, "900", title="ZARA") for _ in range(3)]
    elsewhere = _spend(user, acc, category("Leisure"), "900", title="ZARA")  # another parent: separate group of 1
    _spend(user, acc, clothes, "300", title="H&M")

    [insight] = [i for i in detect_insights(user=user, locale="en") if i["kind"] == "merchant_subcategory"]
    assert insight["actions"][0]["payload"] == {"parent_id": clothes.id, "name": "ZARA", "transaction_ids": [z.id for z in reversed(zara)]}
    assert insight["actions"][0]["label"] == "Move 3 to Clothes › ZARA"

    [s] = [x for x in refresh_insights(user=user, locale="en") if x.insight_key.startswith("merchant_subcategory")]
    assert api.post(f"/api/agent/suggestions/{s.id}/confirm/", {}, format="json").status_code == 200
    child = Category.objects.get(user=user, parent=clothes, name="ZARA")
    assert Transaction.objects.filter(category=child).count() == 3
    assert Transaction.objects.get(id=elsewhere.id).category.name == "Leisure"


@pytest.mark.django_db
def test_subcategory_filing_is_scoped_to_the_user_and_the_parent(user, other_user, make_account, category):
    acc = make_account(user, balance="10000")
    transport = category("Transport")
    mine = _spend(user, acc, transport, "100", title="Bolt")
    already_filed = _spend(user, acc, category("Taxi"), "100", title="Bolt")
    their_acc = make_account(other_user, balance="10000")
    theirs = create_expense_income(
        user=other_user, txn_type="expense", amount=Decimal("100"), account_id=their_acc.id,
        category_id=category("Transport", owner=other_user).id, occurred_on=TODAY, title="Bolt",
    )

    raw = {"type": "create_subcategory", "payload": {"parent_id": transport.id, "name": "Bolt", "transaction_ids": [mine.id, theirs.id]}}
    action, errors = validate_proposal(user, raw)
    assert action is None and errors == [f"transaction_ids {theirs.id} does not exist for this user"]

    child, moved = file_under_subcategory(user=user, parent_id=transport.id, name="Bolt", transaction_ids=[mine.id, already_filed.id, theirs.id])
    assert moved == 1 and Transaction.objects.get(id=mine.id).category_id == child.id
    assert Transaction.objects.get(id=already_filed.id).category.name == "Taxi"  # the user's own choice stays
    assert Transaction.objects.get(id=theirs.id).category.user_id == other_user.id
    again, moved_again = file_under_subcategory(user=user, parent_id=transport.id, name="bolt", transaction_ids=[mine.id])
    assert (again.id, moved_again) == (child.id, 0)  # case-insensitive reuse; idempotent
    with pytest.raises(AppError) as exc:  # three levels are not supported
        file_under_subcategory(user=user, parent_id=child.id, name="Night", transaction_ids=[mine.id])
    assert exc.value.code == error_codes.CATEGORY_DEPTH_EXCEEDED


@pytest.mark.django_db
def test_alternative_actions_cannot_be_applied_together(api, user, make_account, category, agent_on):
    from apps.dues.models import InstallmentPlan
    from apps.dues.services.installments import create_installment

    acc = make_account(user, balance="100000")
    donor, target = _budget(user, category("Café"), "50000"), _budget(user, category("Groceries"), "20000")
    _spend(user, acc, category("Groceries"), "26000")
    plan = create_installment(user=user, title="Phone", installment_amount=Decimal("200"), count=3, start_date=TODAY + timedelta(days=1))
    live = {x.insight_key.split(":")[0]: x for x in refresh_insights(user=user, locale="en")}

    budget, installment = live["budget_over"], live["installment_due"]
    assert budget.response_json["exclusive"] is True and installment.response_json["exclusive"] is True
    for s, selection in ((budget, {}), (budget, {"action_indexes": [1, 2]}), (installment, {"action_indexes": [0, 1]})):
        res = api.post(f"/api/agent/suggestions/{s.id}/confirm/", selection, format="json")
        assert res.status_code == 400 and res.json()["code"] == error_codes.AGENT_ALTERNATIVE_ACTIONS
    assert BudgetLimit.objects.get(id=target.id).limit_amount == Decimal("20000.00")
    assert BudgetLimit.objects.get(id=donor.id).limit_amount == Decimal("50000.00")
    assert InstallmentPlan.objects.get(id=plan.id).paid_count == 0
    # one alternative (plus the navigation link) is fine
    assert api.post(f"/api/agent/suggestions/{budget.id}/confirm/", {"action_indexes": [0, 1]}, format="json").status_code == 200
    assert BudgetLimit.objects.get(id=target.id).limit_amount > Decimal("20000.00")
