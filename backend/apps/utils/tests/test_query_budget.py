"""
No N+1: every parameterless GET endpoint must run the same number of queries whether the user has a few rows
or more than twice as many. Seeds every domain (accounts, transactions, transfers, parties, cheques, installments,
notes, reminders, budgets, assets, agent suggestions) through the services, then compares query counts.
"""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.utils.tests.test_api_surface import API_ROUTES

# Endpoints with a fixed, deliberate per-call side effect or a non-list payload (files, streams, actions).
SKIP = {
    "/api/reports/export/", "/api/reports/export/pdf/", "/api/reports/export/xlsx/",  # file builds, own tests
    "/api/auth/logout/", "/api/auth/me/export/",  # export: measured by its own test (whole-account dump)
}


def _seed(user, n: int, tag: str, make_account, category):
    from apps.agent_ui.models import AgentSuggestion
    from apps.assets.services.assets import create_asset
    from apps.budget.services.budget import upsert_budget
    from apps.dues.services.cheques import create_cheque
    from apps.dues.services.installments import create_installment
    from apps.dues.services.notes import create_note
    from apps.dues.services.parties import create_party
    from apps.dues.services.reminders import create_reminder
    from apps.ledger.services.transactions import create_expense_income, create_transfer

    today = timezone.localdate()
    food = category("Café")
    for i in range(n):
        a = make_account(user, name=f"Acc {tag}{i}", balance="1000000")
        b = make_account(user, name=f"Card {tag}{i}", balance="0", currency="USD")
        party = create_party(user=user, name=f"Party {tag}{i}")
        create_expense_income(user=user, txn_type="expense", amount=Decimal("1000"), account_id=a.id, occurred_on=today, category_id=food.id, party_id=party.id, title=f"shop {tag}{i}")
        create_expense_income(user=user, txn_type="income", amount=Decimal("5000"), account_id=a.id, occurred_on=today - timedelta(days=35), title=f"pay {tag}{i}")
        create_transfer(user=user, from_account_id=a.id, to_account_id=b.id, amount=Decimal("100"), occurred_on=today, to_amount=Decimal("0.25"))
        create_cheque(user=user, amount=Decimal("2000"), currency="AMD", due_date=today + timedelta(days=5 + i), direction="payable", party_id=party.id, cheque_number=f"{tag}{i}")
        create_installment(user=user, title=f"Loan {tag}{i}", installment_amount=Decimal("300"), count=6, start_date=today, party_id=party.id)
        create_note(user=user, title=f"note {tag}{i}", occurred_on=today)
        create_reminder(user=user, title=f"call {tag}{i}", due_at=timezone.now() + timedelta(days=1))
        create_asset(user=user, name=f"Gold {tag}{i}", asset_type="gold", currency="AMD", current_value=Decimal("10"))
        AgentSuggestion.objects.create(user=user, kind="insight", insight_key=f"budget_pace:{tag}{i}", status="pending", expires_at=timezone.now() + timedelta(days=1))
    sub = food.__class__.objects.filter(user=user, kind="expense").exclude(id=food.id)[: n * 2].values_list("id", flat=True)
    for cid in sub:
        upsert_budget(user=user, category_id=cid, year=today.year, month=today.month, limit_amount=Decimal("5000"), currency="AMD")


def _count(api, route) -> tuple[int, int]:
    """Steady state: the first read after new data may refresh derived rows (insights) once — not measured."""
    api.get(route)
    with CaptureQueriesContext(connection) as ctx:
        res = api.get(route)
    return res.status_code, len(ctx.captured_queries)


GET_ROUTES = [r for r in API_ROUTES if "/1/" not in r and r not in SKIP]


@pytest.mark.django_db
def test_list_endpoints_have_no_n_plus_one(api, user, make_account, category, settings):
    settings.AGENT_ENABLED = True
    settings.OPENAI_API_KEY = ""
    _seed(user, 2, "a", make_account, category)
    before = {}
    for route in GET_ROUTES:
        status, n = _count(api, route)
        if status == 200:
            before[route] = n
    _seed(user, 3, "b", make_account, category)  # 2 → 5 of everything
    grown = {}
    for route, n in before.items():
        status, m = _count(api, route)
        assert status == 200, route
        if m > n:
            grown[route] = (n, m)
    assert len(before) > 25, sorted(before)
    assert grown == {}, f"query count grows with data (N+1): {grown}"


@pytest.mark.django_db
def test_reading_insights_again_writes_nothing(api, user, make_account, category, settings):
    """The refresh upserts insights; an unchanged insight must not be re-saved on every read."""
    settings.AGENT_ENABLED = True
    settings.OPENAI_API_KEY = ""
    _seed(user, 3, "a", make_account, category)
    first = api.get("/api/agent/insights/")
    assert first.status_code == 200 and first.json()
    with CaptureQueriesContext(connection) as ctx:
        again = api.get("/api/agent/insights/")
    writes = [q["sql"] for q in ctx.captured_queries if q["sql"].lstrip().upper().startswith(("UPDATE", "INSERT", "DELETE"))]
    assert again.json() == first.json()
    assert writes == []
