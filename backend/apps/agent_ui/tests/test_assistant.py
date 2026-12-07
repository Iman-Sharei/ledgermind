"""Assistant graph: deterministic router + "Ask LedgerMind" (record / advise / budget / answer)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from langchain_core.messages import AIMessage

from apps.agent_ui.services.graph import route_message
from apps.ledger.models import AccountBook, Transaction
from apps.ledger.services.transactions import create_expense_income

TODAY = timezone.localdate()


@pytest.mark.parametrize(
    ("text", "route"),
    [
        ("قهوه ۱۵ هزار درام دیروز", "record"),
        ("spent 2500 AMD on taxi yesterday", "record"),
        ("coffee 1500 AMD", "record"),
        ("got paid 1.5m AMD salary", "record"),
        ("потратил 3000 драм на такси", "record"),
        ("coffee 1500 AMD put it under Restaurants", "record"),  # names a category: still a draft, not a report
        ("قهوه ۱۵ هزار درام بذارش توی Groceries", "record"),
        ("can I buy a car for 5m?", "advise"),
        ("وام ۲۰ میلیون بگیرم؟", "advise"),
        ("loan 1.2m", "advise"),
        ("how much did I spend on taxi last month?", "ask"),
        ("summarize this month", "ask"),
        ("plan my budget", "budget"),
        ("بودجه این ماه رو پیشنهاد بده", "budget"),
        ("set the Café budget to 50k", "ask"),
    ],
)
def test_router(text, route):
    assert route_message(text) == route


def test_router_respects_forced_routes():
    assert route_message("coffee 1500 AMD", hinted="advise") == "advise"
    assert route_message("anything", intent="loan") == "advise"


@pytest.mark.django_db
def test_ask_records_what_the_user_describes(api, user, make_account, agent_on):
    acc = make_account(user, balance="100000")
    body = api.post("/api/agent/ask/", {"message": "قهوه ۱۵ هزار درام دیروز", "locale": "fa"}, format="json").json()
    assert (body["route"], body["kind"]) == ("record", "capture")
    [action] = body["proposed_actions"]
    assert action["type"] == "create_transaction" and action["payload"]["amount"] == "15000.00"
    assert action["label"] == "ثبت خرج 15000.00 AMD در «Cash»"  # a short button label, not the summary sentence
    assert not Transaction.objects.filter(user=user, type="expense").exists()  # nothing until the user confirms
    api.post(f"/api/agent/suggestions/{body['id']}/confirm/", {}, format="json")
    assert AccountBook.objects.get(id=acc.id).balance == Decimal("85000.00")


@pytest.mark.django_db
def test_ask_month_summary_without_llm(api, ready_user):
    prev = (TODAY.replace(day=1) - timedelta(days=1)).replace(day=1)
    body = api.post("/api/agent/ask/", {"message": "summarize the month", "year": prev.year, "month": prev.month}, format="json").json()
    assert (body["route"], body["engine"], body["kind"]) == ("ask", "rules", "advice")
    assert "200000.00" in body["summary"] and "500000.00" in body["summary"]
    # breakdown rolls children up to their parent (Groceries / Restaurants / Café → Food & Dining)
    assert body["numbers_cited"]["top"][0]["name"] == "Food & Dining" and "Food & Dining" in body["rationale"]
    assert body["affordability"] == "unknown"  # an answer is not an affordability verdict


@pytest.mark.django_db
def test_ask_flags_anomalies_with_a_drill_down(api, ready_user, category):
    create_expense_income(
        user=ready_user, txn_type="expense", amount=Decimal("70000"), account_id=ready_user.main_account.id,
        category_id=category("Taxi").id, title="Airport", occurred_on=TODAY,
    )
    body = api.post("/api/agent/ask/", {"message": "how was this month?"}, format="json").json()
    assert [a["name"] for a in body["numbers_cited"]["anomalies"]] == ["Transport"]  # Taxi rolls up to Transport
    assert body["proposed_actions"][0]["type"] == "open_category_drill"


@pytest.mark.django_db
def test_ask_sets_a_named_budget_deterministically(api, user, make_account, category, agent_on):
    make_account(user, balance="1000")
    body = api.post("/api/agent/ask/", {"message": "set the Café budget to 50k"}, format="json").json()
    [action] = body["proposed_actions"]
    assert action["type"] == "upsert_budget_limit"
    assert action["payload"] == {**action["payload"], "category_id": category("Café").id, "limit_amount": "50000.00", "currency": "AMD"}


@pytest.mark.django_db
def test_ask_budget_route_uses_the_planner(api, ready_user):
    body = api.post("/api/agent/ask/", {"message": "plan my budget"}, format="json").json()
    assert body["kind"] == "budget_plan" and body["proposed_actions"]
    assert {a["type"] for a in body["proposed_actions"]} == {"upsert_budget_limit"}


@pytest.mark.django_db
def test_llm_fixes_its_own_proposal_through_the_validated_tool(api, ready_user, fake_llm):
    acc, cafe = ready_user.main_account, ready_user.categories.get(name="Café")
    good = {"type": "expense", "amount": "1500", "account_id": acc.id, "category_id": cafe.id, "title": "Coffee"}
    fake_llm.script = [
        AIMessage(
            content="Checking the account before drafting.",
            tool_calls=[{"name": "propose_action", "args": {"action": "create_transaction", "payload": {**good, "account_id": 999999}}, "id": "p1"}],
        ),
        AIMessage(content="", tool_calls=[{"name": "propose_action", "args": {"action": "create_transaction", "payload": good, "label": "Coffee"}, "id": "p2"}]),
        AIMessage(content='{"summary": "Drafted your coffee; confirm to record it.", "rationale": "From what you told me."}'),
    ]
    body = api.post("/api/agent/ask/", {"message": "please note the coffee I just had, fifteen hundred dram"}, format="json").json()
    assert (body["route"], body["engine"]) == ("ask", "llm")
    assert [a["type"] for a in body["proposed_actions"]] == ["create_transaction"]
    errors = [m.content for m in fake_llm.calls[1] if m.type == "tool"]
    assert "account_id 999999 does not exist" in errors[0]
    assert not Transaction.objects.filter(user=ready_user, title="Coffee", amount=Decimal("1500")).exists()


@pytest.mark.django_db
def test_failed_llm_run_does_not_keep_its_staged_writes(api, ready_user, fake_llm):
    acc = ready_user.main_account
    fake_llm.script = [
        AIMessage(
            content="",
            tool_calls=[{"name": "propose_action", "args": {"action": "create_transaction", "payload": {"type": "expense", "amount": "9", "account_id": acc.id}}, "id": "p1"}],
        ),
        RuntimeError("timeout"),
    ]
    body = api.post("/api/agent/ask/", {"message": "what did I spend most on?"}, format="json").json()
    assert body["engine"] == "rules"
    assert all(a["type"] != "create_transaction" for a in body["proposed_actions"])
