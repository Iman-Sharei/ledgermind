from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.agent_ui.models import AgentSuggestion
from apps.agent_ui.services.insights import detect_insights, refresh_insights
from apps.budget.models import BudgetLimit
from apps.budget.services.budget import upsert_budget
from apps.dues.models import Cheque, InstallmentPlan
from apps.dues.services.installments import create_installment
from apps.ledger.models import AccountBook, Transaction
from apps.ledger.services.transactions import create_expense_income

TODAY = timezone.localdate()


def _kinds(user):
    return {i["kind"]: i for i in detect_insights(user=user, locale="en")}


@pytest.mark.django_db
def test_budget_over_limit_insight(user, make_account, category, agent_on):
    acc = make_account(user, balance="1000")
    cafe = category("Café")
    upsert_budget(user=user, category_id=cafe.id, year=TODAY.year, month=TODAY.month, limit_amount=Decimal("100"), currency="AMD")
    create_expense_income(user=user, txn_type="expense", amount=Decimal("150"), account_id=acc.id, category_id=cafe.id, occurred_on=TODAY)
    insight = _kinds(user)["budget_over"]
    assert insight["severity"] == "high"
    assert insight["actions"][0]["type"] == "open_category_drill"


@pytest.mark.django_db
def test_cash_shortfall_counts_unlinked_payables_within_30_days(user, make_account, agent_on):
    make_account(user, balance="100")
    Cheque.objects.create(user=user, amount=Decimal("300"), due_date=TODAY + timedelta(days=10), direction="payable")
    Cheque.objects.create(user=user, amount=Decimal("9999"), due_date=TODAY + timedelta(days=60), direction="payable")
    insight = _kinds(user)["cash_shortfall"]
    numbers = {k: v for k, v in insight["numbers"].items() if k != "priority"}
    assert numbers == {"currency": "AMD", "payable_30d": "300.00", "cash": "100.00", "gap": "200.00"}
    assert [p["amount"] for p in insight["numbers"]["priority"]] == ["300.00"]  # the 60-day cheque is out of the window


@pytest.mark.django_db
def test_overdue_cheque_offers_status_and_cash_link(api, user, make_account, agent_on):
    acc = make_account(user, balance="0")
    cheque = Cheque.objects.create(user=user, amount=Decimal("250"), due_date=TODAY - timedelta(days=2), direction="receivable", party="Ani")
    [s] = [x for x in refresh_insights(user=user, locale="en") if x.insight_key.startswith("cheque_overdue")]
    assert [a["type"] for a in s.proposed_actions] == ["update_cheque_status", "link_cheque_cash"]
    api.post(f"/api/agent/suggestions/{s.id}/confirm/", {}, format="json")
    cheque.refresh_from_db()
    assert cheque.status == "cleared" and cheque.linked_transaction_id is not None
    assert AccountBook.objects.get(id=acc.id).balance == Decimal("250.00")
    # condition resolved → no longer live
    assert not [x for x in refresh_insights(user=user, locale="en") if x.insight_key.startswith("cheque_overdue")]


@pytest.mark.django_db
def test_installment_due_pays_from_funded_account(api, user, make_account, agent_on):
    make_account(user, name="Poor", balance="10")
    rich = make_account(user, name="Rich", balance="1000")
    plan = create_installment(user=user, title="Phone", installment_amount=Decimal("200"), count=3, start_date=TODAY + timedelta(days=1))
    [s] = [x for x in refresh_insights(user=user, locale="en") if x.insight_key.startswith("installment_due")]
    pay = s.proposed_actions[0]
    assert pay["type"] == "pay_installment_cash" and pay["payload"]["account_id"] == rich.id
    api.post(f"/api/agent/suggestions/{s.id}/confirm/", {"action_indexes": [0]}, format="json")
    assert InstallmentPlan.objects.get(id=plan.id).paid_count == 1
    assert AccountBook.objects.get(id=rich.id).balance == Decimal("800.00")


@pytest.mark.django_db
def test_installment_due_without_funds_opens_it_instead(user, make_account, agent_on):
    make_account(user, name="Poor", balance="10")
    plan = create_installment(user=user, title="Phone", installment_amount=Decimal("200"), count=3, start_date=TODAY + timedelta(days=1))
    [s] = [x for x in refresh_insights(user=user, locale="en") if x.insight_key.startswith("installment_due")]
    assert [(a["type"], a["side_effect"]) for a in s.proposed_actions] == [("suggest_link_cash", False), ("mark_installment_paid", True)]
    assert s.proposed_actions[0]["payload"] == {"plan_id": plan.id}


@pytest.mark.django_db
def test_budget_over_offers_a_new_limit(api, user, make_account, category, agent_on):
    acc = make_account(user, balance="1000")
    cafe = category("Café")
    upsert_budget(user=user, category_id=cafe.id, year=TODAY.year, month=TODAY.month, limit_amount=Decimal("100"), currency="AMD")
    create_expense_income(user=user, txn_type="expense", amount=Decimal("150"), account_id=acc.id, category_id=cafe.id, occurred_on=TODAY)
    [s] = [x for x in refresh_insights(user=user, locale="en") if x.insight_key.startswith("budget_over")]
    assert [a["type"] for a in s.proposed_actions] == ["open_category_drill", "upsert_budget_limit"]
    new_limit = Decimal(s.proposed_actions[1]["payload"]["limit_amount"])
    assert new_limit >= Decimal("1000") and new_limit % 1000 == 0  # AMD rounds to whole thousands
    api.post(f"/api/agent/suggestions/{s.id}/confirm/", {"action_indexes": [1]}, format="json")
    assert BudgetLimit.objects.get(user=user, category=cafe).limit_amount == new_limit


@pytest.mark.django_db
def test_uncategorized_transactions_get_category_proposals(api, user, make_account, agent_on):
    acc = make_account(user, balance="10000")
    taxi = create_expense_income(user=user, txn_type="expense", amount=Decimal("700"), account_id=acc.id, occurred_on=TODAY, title="Yandex taxi")
    create_expense_income(user=user, txn_type="expense", amount=Decimal("5"), account_id=acc.id, occurred_on=TODAY, title="zzqx")
    insight = _kinds(user)["uncategorized"]
    assert insight["numbers"]["count"] == 2
    [action] = insight["actions"]  # only the confident proposal
    assert action["type"] == "set_transaction_category" and action["payload"]["transaction_id"] == taxi.id
    [s] = [x for x in refresh_insights(user=user, locale="en") if x.insight_key.startswith("uncategorized")]
    api.post(f"/api/agent/suggestions/{s.id}/confirm/", {}, format="json")
    assert Transaction.objects.get(id=taxi.id).category.name == "Taxi"


@pytest.mark.django_db
def test_cash_shortfall_prioritises_earliest_payments(user, make_account, agent_on):
    make_account(user, balance="300")
    Cheque.objects.create(user=user, amount=Decimal("200"), due_date=TODAY + timedelta(days=3), direction="payable", party="Rent")
    Cheque.objects.create(user=user, amount=Decimal("250"), due_date=TODAY + timedelta(days=10), direction="payable", party="Gym")
    insight = _kinds(user)["cash_shortfall"]
    assert [(p["label"], p["covered"]) for p in insight["numbers"]["priority"]] == [("Rent", True), ("Gym", False)]
    assert "Rent" in insight["rationale"] and "not covered" in insight["rationale"]


@pytest.mark.django_db
def test_dismissed_insight_is_snoozed_and_resolved_ones_expire(api, user, make_account, agent_on):
    make_account(user, balance="100")
    Cheque.objects.create(user=user, amount=Decimal("300"), due_date=TODAY + timedelta(days=5), direction="payable")
    first = refresh_insights(user=user, locale="en")
    shortfall = next(s for s in first if s.insight_key.startswith("cash_shortfall"))
    assert refresh_insights(user=user, locale="en")[0].id == first[0].id  # deduplicated, not re-created
    api.post(f"/api/agent/suggestions/{shortfall.id}/feedback/", {"action": "dismiss"}, format="json")
    assert not [s for s in refresh_insights(user=user, locale="en") if s.insight_key == shortfall.insight_key]
    assert AgentSuggestion.objects.filter(insight_key=shortfall.insight_key).count() == 1


@pytest.mark.django_db
def test_resolved_insight_expires(user, make_account, agent_on):
    make_account(user, balance="100")
    cheque = Cheque.objects.create(user=user, amount=Decimal("300"), due_date=TODAY + timedelta(days=5), direction="payable")
    live = next(s for s in refresh_insights(user=user, locale="en") if s.insight_key.startswith("cash_shortfall"))
    cheque.status = "cleared"
    cheque.save()
    assert not [s for s in refresh_insights(user=user, locale="en") if s.insight_key.startswith("cash_shortfall")]
    live.refresh_from_db()
    assert live.status == AgentSuggestion.Status.EXPIRED


@pytest.mark.django_db
def test_strip_prefers_insights_and_is_invalidated_by_changes(api, user, make_account, agent_on):
    make_account(user, balance="100")
    empty = api.get("/api/agent/strip/").json()
    assert empty["enabled"] is True and empty["profile_ready"] is False and empty["suggestion_id"] is None
    Cheque.objects.create(user=user, amount=Decimal("300"), due_date=TODAY + timedelta(days=5), direction="payable")
    fresh = api.get("/api/agent/strip/").json()  # cache dropped by the Cheque post_save signal
    assert fresh["kind"] == "insight" and fresh["severity"] == "high" and fresh["actions_count"] >= 1


@pytest.mark.django_db
def test_strip_reuses_advice_instead_of_spamming(api, ready_user, category):
    # a budget on every spent category silences the "no budget yet" insight, so advice is shown
    for name in ("Food & Dining", "Transport"):
        upsert_budget(user=ready_user, category_id=category(name).id, year=TODAY.year, month=TODAY.month, limit_amount=Decimal("999999"), currency="AMD")
    first = api.get("/api/agent/strip/").json()
    from django.core.cache import cache

    cache.clear()
    second = api.get("/api/agent/strip/").json()
    assert first["kind"] == "advice" and first["suggestion_id"] == second["suggestion_id"]
    assert AgentSuggestion.objects.filter(user=ready_user, kind="advice").count() == 1


@pytest.mark.django_db
def test_strip_locale(api, ready_user):
    fa = api.get("/api/agent/strip/?locale=fa").json()
    en = api.get("/api/agent/strip/?locale=en").json()
    assert fa["suggestion"] != en["suggestion"]
    assert api.get("/api/agent/strip/?locale=xx").status_code == 400


@pytest.mark.django_db
def test_budget_plan_proposes_unbudgeted_categories(api, ready_user, category):
    body = api.post("/api/agent/budget-plan/", {"savings_pct": 10}, format="json").json()
    plan = body["numbers_cited"]
    assert plan["currency"] == "AMD" and plan["items"]
    by_name = {i["name"]: i for i in plan["items"]}
    assert by_name["Food & Dining"]["limit"] == "144000.00"  # (80k+60k+20k)×0.9 rounded up to 1000
    confirm = api.post(f"/api/agent/suggestions/{body['id']}/confirm/", {}, format="json")
    assert confirm.status_code == 200
    again = api.post("/api/agent/budget-plan/", {}, format="json").json()
    assert again["numbers_cited"]["items"] == [] and again["proposed_actions"] == []
