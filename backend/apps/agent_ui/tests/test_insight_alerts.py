from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.agent_ui.models import AgentSuggestion
from apps.agent_ui.services.insights import ALERT_SOURCE, alert_insights_all, alert_new_insights
from apps.budget.services.budget import upsert_budget
from apps.dues.models import Reminder
from apps.dues.services.installments import create_installment
from apps.dues.services.notifications import deliver_due_reminders
from apps.ledger.services.transactions import create_expense_income
from apps.settings_app.models import UserSettings

TODAY = timezone.localdate()


def _over_budget(user, make_account, category):
    acc = make_account(user, balance="100000")
    upsert_budget(user=user, category_id=category("Café").id, year=TODAY.year, month=TODAY.month, limit_amount=Decimal("100"), currency="AMD")
    create_expense_income(user=user, txn_type="expense", amount=Decimal("150"), account_id=acc.id, category_id=category("Café").id, occurred_on=TODAY)
    return acc


def _alerts(user):
    return list(Reminder.objects.filter(user=user, source_type=ALERT_SOURCE).order_by("id"))


@pytest.mark.django_db
def test_high_priority_insight_becomes_one_reminder_and_is_delivered(user, make_account, category, agent_on, settings):
    _over_budget(user, make_account, category)
    create_installment(user=user, title="Phone", installment_amount=Decimal("200"), count=3, start_date=TODAY + timedelta(days=1))  # medium
    assert alert_new_insights(user=user) == 1  # default level: high only
    [alert] = _alerts(user)
    insight = AgentSuggestion.objects.get(id=alert.source_id)
    assert insight.insight_key.startswith("budget_over") and alert.title.startswith("“Café” budget exceeded")
    assert alert_new_insights(user=user) == 0  # once per insight key
    settings.NOTIFY_EMAIL_ENABLED = False
    settings.NOTIFY_WEBHOOK_URL = ""
    assert deliver_due_reminders()["in_app_only"] >= 1  # the usual reminder pipeline delivers it
    alert.refresh_from_db()
    assert alert.notified_at is not None


@pytest.mark.django_db
def test_user_controls_the_alert_level(user, make_account, category, agent_on):
    _over_budget(user, make_account, category)
    create_installment(user=user, title="Phone", installment_amount=Decimal("200"), count=3, start_date=TODAY + timedelta(days=1))
    UserSettings.objects.update_or_create(user=user, defaults={"insight_alerts": "off"})
    assert alert_new_insights(user=user) == 0 and _alerts(user) == []
    UserSettings.objects.filter(user=user).update(insight_alerts="medium")
    assert alert_new_insights(user=user) == 2  # high (budget) + medium (installment)


@pytest.mark.django_db
def test_acting_on_or_dismissing_an_insight_closes_its_alert(api, user, make_account, category, agent_on):
    _over_budget(user, make_account, category)
    alert_new_insights(user=user)
    [alert] = _alerts(user)
    res = api.post(f"/api/agent/suggestions/{alert.source_id}/feedback/", {"action": "dismiss"}, format="json")
    assert res.status_code == 200
    alert.refresh_from_db()
    assert alert.is_done is True
    assert alert_new_insights(user=user) == 0  # dismissed → snoozed → no new alert


@pytest.mark.django_db
def test_alert_job_covers_active_users_and_respects_the_agent_switch(user, other_user, make_account, category, agent_on, settings):
    _over_budget(user, make_account, category)
    assert alert_insights_all() == 1
    assert Reminder.objects.filter(user=other_user, source_type=ALERT_SOURCE).count() == 0
    settings.AGENT_ENABLED = False
    assert alert_insights_all() == 0


@pytest.mark.django_db
def test_insight_alerts_setting_is_exposed(api, user):
    assert api.get("/api/settings/").json()["insight_alerts"] == "high"
    assert api.patch("/api/settings/", {"insight_alerts": "medium"}, format="json").json()["insight_alerts"] == "medium"
    assert api.patch("/api/settings/", {"insight_alerts": "loud"}, format="json").status_code == 400
