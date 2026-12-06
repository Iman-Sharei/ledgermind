import json
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.agent_ui.models import AgentEpisode, AgentSuggestion, CategoryCorrection
from apps.agent_ui.services.actions import _LABELS, REGISTRY, normalize_actions
from apps.agent_ui.services.categorizer import suggest_categories
from apps.agent_ui.services.tools import make_propose_tool
from apps.dues.models import Reminder
from apps.dues.services import cash_link
from apps.dues.services.installments import create_installment
from apps.ledger.models import AccountBook, Transaction
from apps.utils import error_codes


def _suggestion(user, actions, **extra):
    return AgentSuggestion.objects.create(
        user=user,
        proposed_actions=normalize_actions(user, actions),
        expires_at=timezone.now() + timedelta(hours=1),
        **extra,
    )


@pytest.mark.django_db
def test_normalize_drops_unknown_invalid_and_foreign(user, other_user, make_account, category):
    mine = make_account(user, balance="100")
    theirs = make_account(other_user, balance="100")
    actions = normalize_actions(
        user,
        [
            {"type": "delete_everything", "payload": {}},
            "not-a-dict",
            {"type": "create_reminder", "payload": {}},  # missing title
            {"type": "create_transaction", "payload": {"type": "expense", "amount": "5", "account_id": theirs.id}},
            {"type": "upsert_budget_limit", "payload": {"category_id": 999999, "limit_amount": "5", "currency": "AMD"}},
            {"type": "create_transaction", "payload": {"type": "expense", "amount": "-5", "account_id": mine.id}},
            {"type": "suggest_link_cash", "payload": {}},  # navigation needs a cheque or plan
            {"type": "create_transaction", "label": "call +374 91 123456", "payload": {"type": "expense", "amount": "5", "account_id": mine.id, "category_id": category("Café").id}},
            {"type": "create_transaction", "payload": {"type": "expense", "amount": "5", "account_id": mine.id, "category_id": category("Café").id}},  # duplicate
        ],
    )
    assert len(actions) == 1
    assert actions[0]["label"] == "call [phone]" and actions[0]["payload"]["amount"] == "5.00"


@pytest.mark.django_db
def test_propose_tool_returns_fixable_errors_and_stages_valid_actions(user, other_user, make_account, category):
    mine = make_account(user, balance="100")
    theirs = make_account(other_user, balance="100")
    staged: list = []
    tool = make_propose_tool(user=user, staged=staged)

    def call(**args):
        return json.loads(tool.invoke(args))

    bad = call(action="create_transaction", payload={"type": "expense", "amount": "-1", "account_id": mine.id})
    assert bad["ok"] is False and bad["errors"][0].startswith("amount:")
    foreign = call(action="create_transaction", payload={"type": "expense", "amount": "5", "account_id": theirs.id})
    assert foreign == {"ok": False, "errors": [f"account_id {theirs.id} does not exist for this user"]}
    unknown = call(action="wire_money", payload={})
    assert unknown["ok"] is False and "allowed:" in unknown["errors"][0]
    ok = call(action="create_transaction", payload={"type": "expense", "amount": "5", "account_id": mine.id, "category_id": category("Café").id}, label="Coffee")
    assert ok["ok"] is True and staged[0]["payload"]["amount"] == "5.00" and staged[0]["side_effect"] is True
    assert not Transaction.objects.filter(user=user, type="expense").exists()  # staging writes nothing


@pytest.mark.django_db
def test_confirm_is_all_or_nothing(api, user, make_account):
    acc = make_account(user, balance="10")
    s = _suggestion(
        user,
        [
            {"type": "create_reminder", "payload": {"title": "Review"}},
            {"type": "create_transaction", "payload": {"type": "expense", "amount": "500", "account_id": acc.id}},
        ],
    )
    resp = api.post(f"/api/agent/suggestions/{s.id}/confirm/", {}, format="json")
    assert resp.status_code == 400 and resp.json()["code"] == error_codes.INSUFFICIENT_BALANCE
    s.refresh_from_db()
    assert s.status == AgentSuggestion.Status.PENDING
    assert not Reminder.objects.filter(user=user).exists()
    assert AccountBook.objects.get(id=acc.id).balance == Decimal("10.00")


@pytest.mark.django_db
def test_confirm_rolls_back_on_conflict(api, user):
    plan = create_installment(user=user, title="Phone", installment_amount=Decimal("100"), count=1, start_date=timezone.localdate())
    cash_link.mark_installment_paid(user=user, plan_id=plan.id)  # now fully paid → the 2nd action fails
    s = _suggestion(
        user,
        [
            {"type": "create_reminder", "payload": {"title": "Review"}},
            {"type": "mark_installment_paid", "payload": {"plan_id": plan.id}},
        ],
    )
    resp = api.post(f"/api/agent/suggestions/{s.id}/confirm/", {}, format="json")
    assert resp.status_code == 409 and resp.json()["code"] == error_codes.INSTALLMENT_FULLY_PAID
    assert not Reminder.objects.filter(user=user).exists()


@pytest.mark.django_db
def test_confirm_selection_overrides_and_idempotency(api, user, make_account, category):
    acc = make_account(user, balance="100")
    s = _suggestion(
        user,
        [
            {"type": "create_reminder", "payload": {"title": "Review", "due_in_days": 1}},
            {"type": "create_transaction", "payload": {"type": "expense", "amount": "20", "account_id": acc.id, "title": "lunch"}},
        ],
    )
    assert api.post(f"/api/agent/suggestions/{s.id}/confirm/", {"action_indexes": [5]}, format="json").status_code == 400
    stray = api.post(f"/api/agent/suggestions/{s.id}/confirm/", {"action_indexes": [1], "overrides": {"0": {"title": "x"}}}, format="json")
    assert stray.status_code == 400
    bad_override = api.post(
        f"/api/agent/suggestions/{s.id}/confirm/", {"action_indexes": [1], "overrides": {"1": {"amount": "-1"}}}, format="json"
    )
    assert bad_override.status_code == 400 and bad_override.json()["code"] == error_codes.AGENT_INVALID_ACTION
    none_match = api.post(f"/api/agent/suggestions/{s.id}/confirm/", {"action_types": ["link_cheque_cash"]}, format="json")
    assert none_match.status_code == 400 and none_match.json()["code"] == error_codes.AGENT_NO_ACTIONS_SELECTED

    ok = api.post(
        f"/api/agent/suggestions/{s.id}/confirm/",
        {"action_indexes": [1], "overrides": {"1": {"category_id": category("Restaurants").id, "amount": "25"}}},
        format="json",
    )
    assert ok.status_code == 200
    txn = Transaction.objects.get(id=ok.json()["results"][0]["transaction_id"])
    assert (txn.amount, txn.category.name, txn.source_type) == (Decimal("25.00"), "Restaurants", "agent")
    assert not Reminder.objects.filter(user=user).exists()  # unselected action not applied

    again = api.post(f"/api/agent/suggestions/{s.id}/confirm/", {}, format="json")
    assert again.status_code == 409 and again.json()["code"] == error_codes.AGENT_SUGGESTION_NOT_CONFIRMABLE
    assert Transaction.objects.filter(user=user, type="expense").count() == 1
    assert AgentEpisode.objects.filter(suggestion=s, feedback="accept").count() == 1
    assert api.get(f"/api/agent/suggestions/{s.id}/").json()["applied_results"][0]["index"] == 1


@pytest.mark.django_db
def test_confirm_time_category_change_is_learned(api, user, make_account, category):
    acc = make_account(user, balance="100")
    draft = {"type": "expense", "amount": "5", "account_id": acc.id, "title": "coffee", "category_id": category("Café").id}
    kept = _suggestion(user, [{"type": "create_transaction", "payload": draft}])
    assert api.post(f"/api/agent/suggestions/{kept.id}/confirm/", {}, format="json").status_code == 200
    assert not CategoryCorrection.objects.filter(user=user).exists()  # the guess was accepted as is

    changed = _suggestion(user, [{"type": "create_transaction", "payload": draft}])
    restaurants = category("Restaurants").id
    resp = api.post(f"/api/agent/suggestions/{changed.id}/confirm/", {"overrides": {"0": {"category_id": restaurants}}}, format="json")
    assert resp.status_code == 200
    row = CategoryCorrection.objects.get(user=user)
    assert (row.title_key, row.from_category_id, row.to_category_id) == ("coffee", category("Café").id, restaurants)
    assert suggest_categories(user=user, title="coffee")[0]["category_id"] == restaurants  # the next draft follows the user


@pytest.mark.django_db
def test_expired_suggestion_cannot_be_confirmed(api, user):
    s = _suggestion(user, [{"type": "create_reminder", "payload": {"title": "x"}}])
    AgentSuggestion.objects.filter(id=s.id).update(expires_at=timezone.now() - timedelta(seconds=1))
    resp = api.post(f"/api/agent/suggestions/{s.id}/confirm/", {}, format="json")
    assert resp.status_code == 409 and resp.json()["code"] == error_codes.AGENT_SUGGESTION_EXPIRED
    s.refresh_from_db()
    assert s.status == AgentSuggestion.Status.EXPIRED
    assert not Reminder.objects.exists()


@pytest.mark.django_db
def test_feedback_rules_and_idor(api, user, other_user):
    s = _suggestion(user, [{"type": "create_reminder", "payload": {"title": "x"}}])
    theirs = _suggestion(other_user, [{"type": "create_reminder", "payload": {"title": "x"}}])
    assert api.post(f"/api/agent/suggestions/{theirs.id}/confirm/", {}, format="json").status_code == 404
    assert api.post(f"/api/agent/suggestions/{theirs.id}/feedback/", {"action": "dismiss"}, format="json").status_code == 404
    assert api.get(f"/api/agent/suggestions/{theirs.id}/").status_code == 404
    assert api.post(f"/api/agent/suggestions/{s.id}/feedback/", {"action": "maybe"}, format="json").status_code == 400
    assert api.post(f"/api/agent/suggestions/{s.id}/feedback/", {"action": "dismiss"}, format="json").json()["status"] == "dismissed"
    assert api.post(f"/api/agent/suggestions/{s.id}/confirm/", {}, format="json").status_code == 409
    theirs.refresh_from_db()
    assert theirs.status == AgentSuggestion.Status.PENDING


@pytest.mark.django_db
def test_navigation_actions_have_no_side_effects(api, user, category):
    s = _suggestion(user, [{"type": "open_category_drill", "payload": {"category_id": category("Café").id, "year": 2026, "month": 1}}])
    body = api.post(f"/api/agent/suggestions/{s.id}/confirm/", {}, format="json").json()
    assert body["status"] == "confirmed" and body["results"][0]["applied"] is False


@pytest.mark.django_db
def test_list_filters(api, user):
    _suggestion(user, [], kind=AgentSuggestion.Kind.INSIGHT, insight_key="k")
    _suggestion(user, [])
    assert api.get("/api/agent/suggestions/?kind=insight").json()["count"] == 1
    assert api.get("/api/agent/suggestions/?status=pending").json()["count"] == 2
    assert api.get("/api/agent/suggestions/?kind=nope").status_code == 400


def test_every_action_type_has_a_payload_built_label():
    assert set(_LABELS) == set(REGISTRY)  # a new action without one would fail at proposal time
