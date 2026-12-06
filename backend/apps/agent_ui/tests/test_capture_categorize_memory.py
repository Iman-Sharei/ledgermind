from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.agent_ui.models import AgentMemoryChunk
from apps.agent_ui.services.capture import parse_capture
from apps.agent_ui.services.categorizer import suggest_categories
from apps.agent_ui.services.memory import _embed_texts, cosine, hash_embed, index_transaction, reindex_user_memory, retrieve_similar
from apps.ledger.models import AccountBook, Transaction
from apps.ledger.services.transactions import create_expense_income, delete_transaction

TODAY = timezone.localdate()


# ---------------------------------------------------------------- "record it for me" (typed text; no SMS)


@pytest.mark.django_db
def test_parse_persian_shorthand(user, make_account, agent_on):
    make_account(user, balance="100000")
    draft = parse_capture(user=user, text="قهوه ۱۵ هزار درام دیروز")
    assert (draft.amount, draft.currency, draft.type) == (Decimal("15000.00"), "AMD", "expense")
    assert draft.occurred_on == TODAY - timedelta(days=1)
    assert draft.title == "قهوه"
    assert draft.category and draft.category["name"] == "Café"


@pytest.mark.django_db
def test_parse_named_account_and_dmy_date(user, make_account, agent_on):
    make_account(user, name="Cash", balance="900000")
    ameria = make_account(user, name="Ameria", balance="100000")
    draft = parse_capture(user=user, text="paid 12,500 AMD for groceries from Ameria on 22.11.2026")
    assert draft.amount == Decimal("12500.00") and draft.account.id == ameria.id
    assert str(draft.occurred_on) == "2026-11-22"


@pytest.mark.django_db
def test_parse_income_and_got_paid(user, make_account, agent_on):
    make_account(user, balance="0")
    draft = parse_capture(user=user, text="got paid 1.5m AMD salary")
    assert (draft.type, draft.amount, draft.title) == ("income", Decimal("1500000.00"), "salary")


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("text", "category_name", "title"),
    [
        ("coffee 1500 AMD put it under Restaurants", "Restaurants", "coffee"),  # beats the "coffee" → Café keyword
        ("قهوه ۱۵ هزار درام توی Groceries", "Groceries", "قهوه"),
        ("taxi 2000 AMD", "Taxi", "taxi"),  # the name is the whole title: keep it
        ("got paid 500 EUR Freelance", "Freelance", "Freelance"),  # income categories for an income draft
    ],
)
def test_parse_named_category_wins_over_guess(user, make_account, agent_on, text, category_name, title):
    make_account(user, balance="100000")
    draft = parse_capture(user=user, text=text)
    assert draft.category["name"] == category_name and draft.category["source"] == "named"
    assert draft.title == title


@pytest.mark.django_db
def test_capture_api_flow_and_currency_guard(api, user, make_account, agent_on, category):
    acc = make_account(user, balance="100000")
    body = api.post("/api/agent/capture/", {"text": "spent 2500 AMD on taxi yesterday"}, format="json").json()
    assert body["kind"] == "capture" and body["route"] == "record"
    assert body["proposed_actions"][0]["type"] == "create_transaction"
    payload = body["proposed_actions"][0]["payload"]
    assert payload["amount"] == "2500.00" and payload["account_id"] == acc.id
    assert not Transaction.objects.filter(user=user, type="expense").exists()  # nothing before confirm
    confirmed = api.post(f"/api/agent/suggestions/{body['id']}/confirm/", {}, format="json")
    assert confirmed.status_code == 200
    assert AccountBook.objects.get(id=acc.id).balance == Decimal("97500.00")
    assert Transaction.objects.get(id=confirmed.json()["results"][0]["transaction_id"]).source_type == "agent"

    eur = api.post("/api/agent/capture/", {"text": "spent 20 EUR on lunch"}, format="json").json()
    assert eur["proposed_actions"] == [] and "no_matching_account" in eur["numbers_cited"]["notes"]
    nothing = api.post("/api/agent/capture/", {"text": "hello there"}, format="json").json()
    assert nothing["proposed_actions"] == [] and "no_amount" in nothing["numbers_cited"]["notes"]
    assert Transaction.objects.filter(user=user, type="expense").count() == 1


@pytest.mark.django_db
def test_capture_never_uses_another_users_account(api, user, other_user, make_account, agent_on):
    theirs = make_account(other_user, balance="100000")
    body = api.post("/api/agent/capture/", {"text": "spent 10 AMD", "account_id": theirs.id}, format="json").json()
    assert body["proposed_actions"] == []


# ---------------------------------------------------------------- categorizer


@pytest.mark.django_db
def test_categorizer_learns_from_own_history_only(user, other_user, make_account, category, agent_on):
    acc = make_account(user, balance="1000")
    theirs = make_account(other_user, balance="1000")
    gym = category("Entertainment")
    for _ in range(2):
        create_expense_income(user=user, txn_type="expense", amount=Decimal("5"), account_id=acc.id, occurred_on=TODAY, title="Gold's Gym", category_id=gym.id)
    their_rent = other_user.categories.get(name="Rent")
    create_expense_income(user=other_user, txn_type="expense", amount=Decimal("5"), account_id=theirs.id, occurred_on=TODAY, title="Mystery shop", category_id=their_rent.id)

    best = suggest_categories(user=user, title="gold's gym", txn_type="expense")[0]
    assert (best["name"], best["source"], best["confidence"]) == ("Entertainment", "history", 1.0)
    assert suggest_categories(user=user, title="Mystery shop", txn_type="expense") == []
    assert suggest_categories(user=user, title="Yandex taxi to airport")[0]["name"] == "Taxi"
    income = suggest_categories(user=user, title="monthly salary", txn_type="income")
    assert income[0]["name"] == "Salary"


@pytest.mark.django_db
def test_categorize_endpoint(api, agent_on):
    resp = api.post("/api/agent/categorize/", {"title": "Netflix"}, format="json")
    assert resp.status_code == 200 and resp.json()[0]["name"] == "Subscriptions"
    assert api.post("/api/agent/categorize/", {"title": ""}, format="json").status_code == 400


@pytest.mark.django_db
def test_llm_category_pick_is_constrained_to_real_ids(user, fake_llm):
    from langchain_core.messages import AIMessage

    fake_llm.script = [AIMessage(content='{"category_id": 999999, "confidence": 0.99}')]
    assert suggest_categories(user=user, title="zzqx", use_llm=True) == []
    cafe = user.categories.get(name="Café")
    fake_llm.script = [AIMessage(content=f'```json\n{{"category_id": {cafe.id}, "confidence": 0.99}}\n```')]
    pick = suggest_categories(user=user, title="zzqx", use_llm=True)[0]
    assert pick["category_id"] == cafe.id and pick["source"] == "llm" and pick["confidence"] == 0.9


# ---------------------------------------------------------------- memory / RAG


def test_hash_embedding_is_lexical():
    coffee = hash_embed("coffee latte morning")
    assert cosine(coffee, hash_embed("latte coffee shop")) > cosine(coffee, hash_embed("apartment rent payment"))


@pytest.mark.parametrize(
    "model,native",
    [("text-embedding-3-small", True), ("text-embedding-3-large", True), ("all-minilm", False), ("nomic-embed-text", False)],
)
def test_embedding_sends_raw_strings_to_compatible_gateways(model, native, settings, monkeypatch):
    """Only OpenAI text-embedding-3 gets client-side tokenisation + `dimensions`; any gateway model (Ollama,
    LM Studio, vLLM) must get check_embedding_ctx_length=False, or it 400s with 'invalid input type'."""
    settings.OPENAI_API_KEY = "gateway-key"
    settings.OPENAI_BASE_URL = "http://127.0.0.1:11434/v1"
    settings.OPENAI_EMBEDDING_MODEL = model
    captured = {}

    class _FakeEmbeddings:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        def embed_documents(self, texts):
            return [[0.0, 1.0] for _ in texts]

    monkeypatch.setattr("langchain_openai.OpenAIEmbeddings", _FakeEmbeddings)
    assert _embed_texts(["coffee at the supermarket"]) == [[0.0, 1.0]]
    assert captured["base_url"] == "http://127.0.0.1:11434/v1"
    if native:
        assert "dimensions" in captured and captured.get("check_embedding_ctx_length") is None
    else:
        assert captured["check_embedding_ctx_length"] is False and "dimensions" not in captured


@pytest.mark.django_db
def test_memory_index_retrieve_and_forget(user, make_account, agent_on):
    acc = make_account(user, balance="1000")
    txn = create_expense_income(user=user, txn_type="expense", amount=Decimal("5"), account_id=acc.id, occurred_on=TODAY, title="Dentist appointment", note="root canal")
    other = create_expense_income(user=user, txn_type="expense", amount=Decimal("5"), account_id=acc.id, occurred_on=TODAY, title="Groceries weekly")
    index_transaction(txn)
    index_transaction(other)
    hits = retrieve_similar(user=user, query="dentist")
    assert hits and hits[0]["source_id"] == txn.id
    AgentMemoryChunk.objects.filter(source_id=other.id).update(embedding_model="text-embedding-3-small")
    assert all(h["source_id"] != other.id for h in retrieve_similar(user=user, query="groceries weekly"))
    delete_transaction(user=user, txn_id=txn.id)
    assert not AgentMemoryChunk.objects.filter(source_id=txn.id).exists()  # privacy: deleted data leaves RAG


@pytest.mark.django_db
def test_reindex_endpoint(api, user, make_account, agent_on):
    acc = make_account(user, balance="1000")
    create_expense_income(user=user, txn_type="expense", amount=Decimal("5"), account_id=acc.id, occurred_on=TODAY, title="Gym membership")
    assert api.post("/api/agent/memory/reindex/").json()["indexed"] >= 1
    assert api.post("/api/agent/memory/reindex/?async=1").status_code == 202
    assert reindex_user_memory(user=user) >= 1
