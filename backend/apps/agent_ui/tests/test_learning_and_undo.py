"""Feedback learning, "why?", local-time alerts, the amount follow-up, and undo of confirmed actions (ADR 0005)."""

from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from actlog.models import ActLog
from django.utils import timezone

from apps.agent_ui.models import AgentEpisode, AgentSuggestion, CategoryCorrection
from apps.agent_ui.services import learning
from apps.agent_ui.services.categorizer import suggest_categories
from apps.agent_ui.services.insights import alert_insights_all, alert_new_insights, local_hour, refresh_insights
from apps.budget.models import BudgetLimit
from apps.budget.services.budget import upsert_budget
from apps.dues.models import Cheque, InstallmentPlan, Reminder
from apps.dues.services.installments import create_installment
from apps.ledger.models import AccountBook, Transaction
from apps.ledger.services.transactions import create_expense_income, update_expense_income
from apps.utils import audit_constants

TODAY = timezone.localdate()


def _over_budget(user, make_account, category):
    acc = make_account(user, balance="100000")
    upsert_budget(user=user, category_id=category("Café").id, year=TODAY.year, month=TODAY.month, limit_amount=Decimal("100"), currency="AMD")
    create_expense_income(user=user, txn_type="expense", amount=Decimal("150"), account_id=acc.id, category_id=category("Café").id, occurred_on=TODAY)
    return acc


def _feedback(user, kind: str, *, accepts=0, dismisses=0):
    for i in range(accepts + dismisses):
        s = AgentSuggestion.objects.create(user=user, kind="insight", insight_key=f"{kind}:{i}:old", status="dismissed")
        AgentEpisode.objects.create(user=user, suggestion=s, feedback="accept" if i < accepts else "dismiss")


# ---------------------------------------------------------------- learning: insights


def test_kind_standing_rules():
    assert learning.KindStats(accepts=0, dismisses=3).standing == "demoted"
    assert learning.KindStats(accepts=1, dismisses=3).standing == "normal"
    assert learning.KindStats(accepts=2, dismisses=0).standing == "boosted"
    assert learning.KindStats(accepts=2, dismisses=2).standing == "normal"
    assert learning.alert_allowed(stats=learning.KindStats(dismisses=5), severity_rank=0, threshold_rank=0)  # urgent: never silenced
    assert not learning.alert_allowed(stats=learning.KindStats(dismisses=5), severity_rank=1, threshold_rank=1)
    assert learning.alert_allowed(stats=learning.KindStats(accepts=3), severity_rank=1, threshold_rank=0)  # boosted: one level earlier


def test_snooze_grows_with_dismissals(settings):
    settings.AGENT_DISMISS_SNOOZE_DAYS = 7
    assert learning.snooze_days(None) == 7
    assert learning.snooze_days(learning.KindStats(dismisses=1)) == 7
    assert learning.snooze_days(learning.KindStats(dismisses=3)) == 21
    assert learning.snooze_days(learning.KindStats(dismisses=9)) == 28


@pytest.mark.django_db
def test_demoted_kind_is_listed_last_and_not_alerted(user, make_account, category, agent_on):
    from apps.settings_app.models import UserSettings

    _over_budget(user, make_account, category)
    create_installment(user=user, title="Phone", installment_amount=Decimal("200"), count=3, start_date=TODAY + timedelta(days=1))
    UserSettings.objects.update_or_create(user=user, defaults={"insight_alerts": "medium"})
    _feedback(user, "installment_due", dismisses=3)
    assert alert_new_insights(user=user) == 1  # the budget one; the installment kind was muted by the user's dismissals
    live = refresh_insights(user=user)
    installment = next(s for s in live if s.insight_key.startswith("installment_due"))
    why = installment.response_json["why"]
    assert why["learned"] == {"accepts": 0, "dismisses": 3, "standing": "demoted"} and why["note"]
    assert why["rule"].startswith("The next installment") and why["facts"]


@pytest.mark.django_db
def test_why_is_exposed_on_insights(api, user, make_account, category, agent_on):
    _over_budget(user, make_account, category)
    body = api.get("/api/agent/insights/").json()
    items = body if isinstance(body, list) else body.get("results") or body.get("insights") or []
    assert items and items[0]["why"]["rule"] and "learned" in items[0]["why"]


# ---------------------------------------------------------------- learning: categories


@pytest.mark.django_db
def test_categorizer_learns_from_corrections(user, make_account, category):
    acc = make_account(user, balance="100000")
    for _ in range(2):
        create_expense_income(user=user, txn_type="expense", amount=Decimal("5"), account_id=acc.id, category_id=category("Restaurants").id, title="Tashir pizza", occurred_on=TODAY)
    assert suggest_categories(user=user, title="Tashir pizza")[0]["category_id"] == category("Restaurants").id
    txn = create_expense_income(user=user, txn_type="expense", amount=Decimal("5"), account_id=acc.id, category_id=category("Restaurants").id, title="Tashir pizza", occurred_on=TODAY)
    update_expense_income(user=user, txn_id=txn.id, category_id=category("Groceries").id)  # the user's correction
    correction = CategoryCorrection.objects.get()
    assert (correction.from_category_id, correction.to_category_id, correction.title_key) == (category("Restaurants").id, category("Groceries").id, "tashir pizza")
    best = suggest_categories(user=user, title="Tashir pizza")[0]
    assert best["category_id"] == category("Groceries").id and best["source"] == "correction"


@pytest.mark.django_db
def test_unchanged_category_records_nothing(user, make_account, category):
    acc = make_account(user, balance="100")
    txn = create_expense_income(user=user, txn_type="expense", amount=Decimal("5"), account_id=acc.id, category_id=category("Café").id, title="x", occurred_on=TODAY)
    update_expense_income(user=user, txn_id=txn.id, title="y")
    assert not CategoryCorrection.objects.exists()


# ---------------------------------------------------------------- alerts on the user's clock


@pytest.mark.django_db
def test_alerts_follow_the_users_local_hour(user, make_account, category, agent_on, settings):
    settings.AGENT_ALERT_LOCAL_HOURS = [9]
    user.timezone = "Asia/Yerevan"  # UTC+4
    user.save(update_fields=["timezone"])
    _over_budget(user, make_account, category)
    at_5_utc = datetime(2026, 12, 5, 5, 0, tzinfo=ZoneInfo("UTC"))  # 09:00 in Yerevan
    assert local_hour(user, at_5_utc) == 9
    assert alert_insights_all(now=at_5_utc - timedelta(hours=1)) == 0
    assert alert_insights_all(now=at_5_utc) == 1


def test_unknown_timezone_falls_back(settings):
    class U:
        timezone = "Mars/Olympus"

    now = datetime(2026, 12, 5, 5, 0, tzinfo=ZoneInfo("UTC"))
    assert local_hour(U(), now) == now.astimezone(ZoneInfo(settings.TIME_ZONE)).hour


# ---------------------------------------------------------------- follow-up question


@pytest.mark.django_db
def test_missing_amount_gets_a_follow_up_and_the_reply_completes_it(api, user, make_account, agent_on):
    make_account(user, name="Main", balance="100000")
    first = api.post("/api/agent/ask/", {"message": "spent on coffee yesterday"}, format="json").json()
    assert first["route"] == "record" and first["numbers_cited"]["needs"] == ["amount"] and first["proposed_actions"] == []
    assert "coffee" in first["summary"]
    second = api.post("/api/agent/ask/", {"message": "1500", "thread_id": first["thread_id"]}, format="json").json()
    [action] = second["proposed_actions"]
    assert action["type"] == "create_transaction" and action["payload"]["amount"] == "1500.00"
    assert second["numbers_cited"]["needs"] == []
    # without the thread a bare number is a fresh draft, not glued to old text
    alone = api.post("/api/agent/ask/", {"message": "1500"}, format="json").json()
    assert "coffee" not in alone["proposed_actions"][0]["payload"].get("title", "").lower()


# ---------------------------------------------------------------- undo


def _confirmed(api, user, actions):
    s = AgentSuggestion.objects.create(user=user, kind="advice", proposed_actions=actions, expires_at=timezone.now() + timedelta(hours=1))
    res = api.post(f"/api/agent/suggestions/{s.id}/confirm/", {}, format="json")
    assert res.status_code == 200, res.json()
    return s


@pytest.mark.django_db
def test_undo_reverses_every_action_atomically(api, user, make_account, category, agent_on):
    acc = make_account(user, name="Main", balance="1000")
    txn = create_expense_income(user=user, txn_type="expense", amount=Decimal("10"), account_id=acc.id, category_id=category("Café").id, title="x", occurred_on=TODAY)
    upsert_budget(user=user, category_id=category("Taxi").id, year=TODAY.year, month=TODAY.month, limit_amount=Decimal("50"), currency="AMD")
    cheque = Cheque.objects.create(user=user, amount=Decimal("5"), due_date=TODAY, direction="payable")
    cheque_status = cheque.status
    plan = create_installment(user=user, title="Phone", installment_amount=Decimal("20"), count=3, start_date=TODAY)
    s = _confirmed(
        api,
        user,
        [
            {"type": "create_transaction", "label": "a", "payload": {"type": "expense", "amount": "100", "account_id": acc.id, "title": "agent"}},
            {"type": "set_transaction_category", "label": "b", "payload": {"transaction_id": txn.id, "category_id": category("Groceries").id}},
            {"type": "upsert_budget_limit", "label": "c", "payload": {"category_id": category("Taxi").id, "limit_amount": "80", "currency": "AMD"}},
            {"type": "upsert_budget_limit", "label": "d", "payload": {"category_id": category("Groceries").id, "limit_amount": "30", "currency": "AMD"}},
            {"type": "update_cheque_status", "label": "e", "payload": {"cheque_id": cheque.id, "status": "cleared"}},
            {"type": "pay_installment_cash", "label": "f", "payload": {"plan_id": plan.id, "account_id": acc.id}},
            {"type": "create_reminder", "label": "g", "payload": {"title": "check"}},
        ],
    )
    assert AccountBook.objects.get(id=acc.id).balance == Decimal("870")
    res = api.post(f"/api/agent/suggestions/{s.id}/undo/", format="json")
    assert res.status_code == 200, res.json()
    assert res.json()["status"] == "undone" and len(res.json()["results"]) == 7
    assert AccountBook.objects.get(id=acc.id).balance == Decimal("990")  # both agent transactions reversed
    assert Transaction.objects.get(id=txn.id).category_id == category("Café").id
    assert BudgetLimit.objects.get(user=user, category=category("Taxi")).limit_amount == Decimal("50")
    assert not BudgetLimit.objects.filter(user=user, category=category("Groceries")).exists()
    assert Cheque.objects.get(id=cheque.id).status == cheque_status != "cleared"
    assert InstallmentPlan.objects.get(id=plan.id).paid_count == 0
    assert not Reminder.objects.filter(user=user, title="check").exists()
    assert ActLog.objects.filter(action=audit_constants.AGENT_SUGGESTION_UNDONE, user=user).count() == 1
    assert AgentEpisode.objects.filter(suggestion=s, feedback="dismiss", user_note="undone").exists()
    again = api.post(f"/api/agent/suggestions/{s.id}/undo/", format="json")
    assert again.status_code == 409 and again.json()["code"] == "agent_undo_unavailable"


@pytest.mark.django_db
def test_undo_refuses_to_overwrite_a_later_edit(api, user, make_account, agent_on):
    acc = make_account(user, name="Main", balance="1000")
    s = _confirmed(api, user, [{"type": "create_transaction", "label": "a", "payload": {"type": "expense", "amount": "100", "account_id": acc.id}}])
    txn_id = s.__class__.objects.get(id=s.id).applied_results[0]["transaction_id"]
    Transaction.objects.filter(id=txn_id).update(updated_at=timezone.now() + timedelta(minutes=5))
    res = api.post(f"/api/agent/suggestions/{s.id}/undo/", format="json")
    assert res.status_code == 409 and res.json()["code"] == "agent_undo_conflict"
    assert Transaction.objects.filter(id=txn_id).exists()  # nothing changed
    assert AgentSuggestion.objects.get(id=s.id).status == "confirmed"


@pytest.mark.django_db
def test_undo_window_and_ownership(api, user, other_user, make_account, agent_on, settings):
    acc = make_account(user, name="Main", balance="1000")
    s = _confirmed(api, user, [{"type": "create_transaction", "label": "a", "payload": {"type": "expense", "amount": "1", "account_id": acc.id}}])
    from rest_framework.test import APIClient

    intruder = APIClient()
    intruder.force_authenticate(other_user)
    assert intruder.post(f"/api/agent/suggestions/{s.id}/undo/", format="json").status_code == 404
    AgentSuggestion.objects.filter(id=s.id).update(updated_at=timezone.now() - timedelta(hours=settings.AGENT_UNDO_WINDOW_HOURS + 1))
    res = api.post(f"/api/agent/suggestions/{s.id}/undo/", format="json")
    assert res.status_code == 409 and res.json()["code"] == "agent_undo_unavailable"


@pytest.mark.django_db
def test_pending_suggestion_cannot_be_undone(api, user, agent_on):
    s = AgentSuggestion.objects.create(user=user, kind="advice")
    assert api.post(f"/api/agent/suggestions/{s.id}/undo/", format="json").json()["code"] == "agent_undo_unavailable"
