from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from apps.ledger.services.transactions import create_expense_income


class ScriptedChatModel(BaseChatModel):
    """Deterministic stand-in for ChatOpenAI: replays AIMessages / raises scripted exceptions."""

    script: list = Field(default_factory=list)
    calls: list = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls.append(messages)
        item = self.script.pop(0) if self.script else AIMessage(content="{}")
        if isinstance(item, Exception):
            raise item
        return ChatResult(generations=[ChatGeneration(message=item)])


@pytest.fixture
def fake_llm(monkeypatch, settings):
    """Route every LLM call through a scripted model; returns it so tests can set `script`."""
    settings.OPENAI_API_KEY = "test-key"
    model = ScriptedChatModel()
    monkeypatch.setattr("apps.agent_ui.services.llm.get_chat_model", lambda **kwargs: model)
    # keep embeddings offline even though a key is "configured"
    monkeypatch.setattr("apps.agent_ui.services.memory._embed_texts", lambda texts: [__import__("apps.agent_ui.services.memory", fromlist=["hash_embed"]).hash_embed(t) for t in texts])
    monkeypatch.setattr("apps.agent_ui.services.memory.embedding_model_name", lambda: "hash-256")
    return model


@pytest.fixture
def agent_on(settings):
    settings.AGENT_ENABLED = True
    settings.OPENAI_API_KEY = ""
    return settings


def _first_of_prev_month(today):
    return (today.replace(day=1) - timedelta(days=1)).replace(day=1)


@pytest.fixture
def ready_user(user, make_account, category, agent_on):
    """Two months of history: salary 500k, ~200k spend last month, a little this month (AMD)."""
    today = timezone.localdate()
    prev = _first_of_prev_month(today)
    acc = make_account(user, name="Main", balance="1000000")
    plan = [
        ("income", "500000", None, "Salary", prev.replace(day=1)),
        ("expense", "80000", "Groceries", "SAS market", prev.replace(day=3)),
        ("expense", "60000", "Restaurants", "Dinner", prev.replace(day=10)),
        ("expense", "40000", "Taxi", "Yandex Go", prev.replace(day=15)),
        ("expense", "20000", "Café", "Coffee", prev.replace(day=20)),
        ("expense", "5000", "Café", "Coffee", today.replace(day=1)),
    ]
    for txn_type, amount, cat_name, title, when in plan:
        create_expense_income(
            user=user,
            txn_type=txn_type,
            amount=Decimal(amount),
            account_id=acc.id,
            category_id=category(cat_name).id if cat_name else category("Salary", "income").id,
            title=title,
            occurred_on=when,
        )
    user.main_account = acc
    return user
