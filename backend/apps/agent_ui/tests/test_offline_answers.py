from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.agent_ui.services.answers import detect_topic
from apps.budget.services.budget import upsert_budget
from apps.dues.models import Cheque, Party
from apps.dues.services.installments import create_installment
from apps.ledger.models import FxRate
from apps.ledger.services.transactions import create_expense_income

TODAY = timezone.localdate()


def _ask(api, message, **extra):
    res = api.post("/api/agent/ask/", {"message": message, **extra}, format="json")
    assert res.status_code in (200, 201), res.content
    return res.json()


@pytest.mark.django_db
@pytest.mark.parametrize(
    "message, topic, category",
    [
        ("What's my balance?", "balance", None),
        ("موجودی حساب‌هام چقدره؟", "balance", None),
        ("Какой у меня баланс?", "balance", None),
        ("Որքա՞ն է իմ մնացորդը", "balance", None),
        ("What payments are due?", "dues", None),
        ("چه قسط‌هایی دارم؟", "dues", None),
        ("Какие платежи предстоят?", "dues", None),
        ("Ինչ վճարումներ ունեմ", "dues", None),
        ("How is my budget doing?", "budget", None),
        ("بودجه‌ام چطوره؟", "budget", None),
        ("как мой бюджет по Taxi", "budget", "Taxi"),
        ("How much did I spend on taxi?", "category", "Taxi"),
        ("Food & Dining this month", "category", "Food & Dining"),
        ("show my current spending", "month", None),  # "Rent" must not match inside "current"
        ("summarize the month", "month", None),
    ],
)
def test_topic_detection_is_multilingual_and_uses_the_users_own_categories(user, message, topic, category):
    found, cat = detect_topic(message, user=user)
    assert (found, cat.name if cat else None) == (topic, category)


@pytest.mark.django_db
def test_balance_answer_lists_accounts_and_net_worth(api, user, make_account, agent_on):
    make_account(user, name="Main", balance="400000")
    make_account(user, name="Euro", currency="EUR", balance="100")
    FxRate.objects.create(base="EUR", quote="AMD", rate=Decimal("420"), as_of=TODAY, source="manual")
    body = _ask(api, "what's my balance?")
    assert (body["route"], body["engine"], body["numbers_cited"]["topic"]) == ("ask", "rules", "balance")
    assert body["summary"] == "Balance: 400000.00 AMD, 100.00 EUR."
    assert "Main: 400000.00 AMD" in body["rationale"] and "Net worth: 442000.00 AMD" in body["rationale"]
    ru = _ask(api, "какой у меня баланс?", locale="ru")
    assert ru["summary"] == "Баланс: 400000.00 AMD, 100.00 EUR."


@pytest.mark.django_db
def test_dues_answer_covers_cheques_installments_receivables_and_parties(api, user, make_account, agent_on):
    make_account(user, balance="1000")
    cheque = Cheque.objects.create(user=user, amount=Decimal("300"), due_date=TODAY + timedelta(days=5), direction="payable", party="Landlord")
    plan = create_installment(user=user, title="Phone", installment_amount=Decimal("200"), count=3, start_date=TODAY + timedelta(days=10))
    Cheque.objects.create(user=user, amount=Decimal("50"), due_date=TODAY + timedelta(days=3), direction="receivable", party="Ani")
    Cheque.objects.create(user=user, amount=Decimal("999"), due_date=TODAY + timedelta(days=90), direction="payable")  # outside 30 days
    Party.objects.create(user=user, name="Aram", balance=Decimal("-75"))
    body = _ask(api, "what payments are due?")
    assert body["numbers_cited"]["topic"] == "dues"
    assert body["summary"] == "2 payments due in the next 30 days (500.00 AMD)."
    assert "1 payments coming to you (50.00 AMD)." in body["rationale"] and "You owe Aram 75.00 AMD." in body["rationale"]
    assert [a["payload"] for a in body["proposed_actions"]] == [{"cheque_id": cheque.id}, {"plan_id": plan.id}]


@pytest.mark.django_db
def test_budget_answer_explains_the_rules_and_proposes_fixes(api, user, make_account, category, agent_on):
    acc = make_account(user, balance="100000")
    upsert_budget(user=user, category_id=category("Groceries").id, year=TODAY.year, month=TODAY.month, limit_amount=Decimal("20000"), currency="AMD")
    upsert_budget(user=user, category_id=category("Café").id, year=TODAY.year, month=TODAY.month, limit_amount=Decimal("50000"), currency="AMD", account_id=acc.id)
    create_expense_income(user=user, txn_type="expense", amount=Decimal("26000"), account_id=acc.id, category_id=category("Groceries").id, occurred_on=TODAY)
    body = _ask(api, "how is my budget?")
    assert body["numbers_cited"]["topic"] == "budget"
    assert body["summary"] == f"2 budgets for {TODAY:%Y-%m}: 1 over the limit, 0 on pace to exceed."
    assert "Groceries: 26000.00 of 20000.00 AMD (130%)" in body["rationale"]
    assert "Spending in subcategories counts toward the parent category's budget." in body["rationale"]
    assert "The “Café” budget counts only spending from Cash." in body["rationale"]
    assert {a["type"] for a in body["proposed_actions"]} == {"upsert_budget_limit", "shift_budget_limit"}


@pytest.mark.django_db
def test_category_answer_compares_with_last_month(api, user, make_account, category, agent_on):
    acc = make_account(user, balance="100000")
    taxi = category("Taxi")
    last_month = TODAY.replace(day=1) - timedelta(days=1)
    for amount, day, title in (("500", last_month, "Bolt"), ("900", TODAY, "Yandex Go"), ("600", TODAY, "Bolt")):
        create_expense_income(user=user, txn_type="expense", amount=Decimal(amount), account_id=acc.id, category_id=taxi.id, occurred_on=day, title=title)
    body = _ask(api, "how much did I spend on taxi?")
    assert body["numbers_cited"]["topic"] == "category"
    assert body["summary"] == f"Taxi: 1500.00 AMD in {TODAY:%Y-%m} (+1000.00 vs last month, 2 transactions)."
    assert body["rationale"].startswith("Largest: Yandex Go 900.00, Bolt 600.00")
    assert body["proposed_actions"][0]["type"] == "open_category_drill"


@pytest.mark.django_db
def test_budget_rules_endpoint_for_the_settings_page(api, user, make_account, category, agent_on):
    acc = make_account(user, balance="1000")
    upsert_budget(user=user, category_id=category("Café").id, year=TODAY.year, month=TODAY.month, limit_amount=Decimal("5000"), currency="AMD", account_id=acc.id)
    body = api.get("/api/agent/budget-rules/?locale=hy").json()
    assert (body["year"], body["month"], len(body["budgets"])) == (TODAY.year, TODAY.month, 1)
    assert "Ենթակատեգորիաների ծախսերը հաշվվում են մայր կատեգորիայի բյուջեում։" in body["rules"]
    assert any("«Café»" in r and "«Cash»" in r for r in body["rules"])
    assert body["summary"].startswith(f"{TODAY:%Y-%m}-ի 1 բյուջե")
    empty = api.get(f"/api/agent/budget-rules/?year={TODAY.year - 1}&month=1").json()
    assert empty["budgets"] == [] and empty["summary"] == f"No budgets for {TODAY.year - 1}-01 yet."
