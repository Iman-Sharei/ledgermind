"""LLM resilience and spend control (ADR 0005): retries, circuit breaker, usage/cost per run, daily caps."""

import json
from decimal import Decimal

import pytest
from actlog.models import ActLog
from django.core.cache import cache
from langchain_core.messages import AIMessage

from apps.agent_ui.models import AgentRun
from apps.agent_ui.services import llm
from apps.agent_ui.services.graph import prompt_version
from apps.utils import audit_constants

ADVISE = {"message": "should I take a loan?", "intent": "loan", "amount": "1200000", "term_months": 12}


def _final(summary="ok", usage=None):
    msg = AIMessage(content=json.dumps({"summary": summary, "rationale": "r"}))
    if usage:
        msg.usage_metadata = usage
    return msg


class _Status(Exception):
    def __init__(self, status_code):
        super().__init__(f"http {status_code}")
        self.status_code = status_code


def _advise(api):
    res = api.post("/api/agent/advise/", ADVISE, format="json")
    assert res.status_code == 200
    return res.json()


@pytest.mark.django_db
@pytest.mark.parametrize("error", [TimeoutError("slow"), ConnectionError("reset"), _Status(429), _Status(503)], ids=["timeout", "conn", "429", "503"])
def test_transient_errors_are_retried(api, ready_user, fake_llm, error):
    fake_llm.script = [error, _final("second try")]
    body = _advise(api)
    assert body["engine"] == "llm" and body["summary"] == "second try" and body["fallback"] == ""
    run = AgentRun.objects.get()
    assert (run.llm_calls, run.llm_failures, run.engine, run.fallback) == (1, 0, "llm", "")


@pytest.mark.django_db
@pytest.mark.parametrize("error", [_Status(400), _Status(401), ValueError("bad")], ids=["400", "401", "bug"])
def test_permanent_errors_are_not_retried(api, ready_user, fake_llm, error):
    fake_llm.script = [error, _final("never used")]
    body = _advise(api)
    assert body["engine"] == "rules" and body["fallback"] == "llm_error"
    assert len(fake_llm.script) == 1  # the second message was never requested
    assert AgentRun.objects.get().llm_failures == 1


@pytest.mark.django_db
def test_retries_stop_at_max_and_respect_the_deadline(settings, fake_llm):
    settings.AGENT_LLM_MAX_RETRIES = 2
    fake_llm.script = [TimeoutError(), TimeoutError(), TimeoutError(), _final()]
    assert llm.call_model(fake_llm, []) is None
    assert len(fake_llm.script) == 1  # 1 try + 2 retries
    fake_llm.script = [TimeoutError(), _final()]
    assert llm.call_model(fake_llm, [], deadline=0) is None  # no time left → no retry
    assert len(fake_llm.script) == 1


def test_backoff_is_jittered_and_capped(settings):
    settings.AGENT_LLM_BACKOFF_BASE_SECONDS, settings.AGENT_LLM_BACKOFF_MAX_SECONDS = 0.5, 4
    delays = [llm.backoff_delay(10) for _ in range(200)]
    assert max(delays) <= 4 and min(delays) >= 0 and len(set(delays)) > 100


@pytest.mark.django_db
def test_circuit_breaker_opens_short_circuits_and_probes(api, ready_user, fake_llm, settings):
    settings.AGENT_LLM_BREAKER_THRESHOLD = 2
    settings.AGENT_LLM_MAX_RETRIES = 0
    fake_llm.script = [TimeoutError(), TimeoutError()]
    _advise(api)
    _advise(api)
    calls = len(fake_llm.calls)
    fake_llm.script = [_final("must not be asked")]
    body = _advise(api)
    assert body["engine"] == "rules" and body["fallback"] == "breaker_open"
    assert len(fake_llm.calls) == calls  # open → no call at all
    cache.delete("agent:llm:breaker:probe")  # cooldown over
    body = _advise(api)
    assert body["engine"] == "llm"  # probe succeeded → closed
    assert not llm.breaker_open()


@pytest.mark.django_db
def test_failed_probe_reopens_the_breaker(fake_llm, settings):
    settings.AGENT_LLM_BREAKER_THRESHOLD = 1
    settings.AGENT_LLM_MAX_RETRIES = 0
    fake_llm.script = [TimeoutError()]
    llm.call_model(fake_llm, [])
    assert llm.breaker_open()
    cache.delete("agent:llm:breaker:probe")
    fake_llm.script = [TimeoutError()]
    assert llm.call_model(fake_llm, []) is None  # the probe
    assert llm.breaker_open()


@pytest.mark.django_db
def test_usage_cost_and_prompt_version_are_recorded(api, ready_user, fake_llm, settings):
    settings.AGENT_LLM_PRICE_INPUT_PER_MTOK, settings.AGENT_LLM_PRICE_CACHED_INPUT_PER_MTOK = 0.15, 0.075
    settings.AGENT_LLM_PRICE_OUTPUT_PER_MTOK = 0.60
    usage = {"input_tokens": 1000, "output_tokens": 200, "total_tokens": 1200, "input_token_details": {"cache_read": 400}}
    fake_llm.script = [_final(usage=usage)]
    body = _advise(api)
    run = AgentRun.objects.get()
    assert (run.input_tokens, run.cached_tokens, run.output_tokens) == (1000, 400, 200)
    # 600 fresh × 0.15 + 400 cached × 0.075 + 200 out × 0.60, per million
    assert run.cost_usd == Decimal("0.000240")
    assert run.prompt_version == prompt_version() == body["prompt_version"]
    assert run.suggestion_id == body["id"] and run.entry == "advise" and run.route == "advise"
    assert prompt_version().startswith("assistant-v3+")


@pytest.mark.django_db
def test_offline_runs_are_recorded_as_offline(api, ready_user):
    body = _advise(api)
    assert body["engine"] == "rules" and body["fallback"] == "offline"
    assert AgentRun.objects.get().fallback == "offline"


@pytest.mark.django_db
def test_daily_token_cap_switches_to_rules_and_audits_once(api, ready_user, fake_llm, settings, user):
    settings.AGENT_DAILY_TOKEN_CAP = 1000
    AgentRun.objects.create(user=user, entry="ask", input_tokens=900, output_tokens=100)
    fake_llm.script = [_final("not allowed"), _final("not allowed")]
    first, second = _advise(api), _advise(api)
    assert first["fallback"] == second["fallback"] == "daily_cap" and first["engine"] == "rules"
    assert fake_llm.calls == []
    assert ActLog.objects.filter(action=audit_constants.AGENT_LLM_CAP_REACHED, user=user).count() == 1


@pytest.mark.django_db
def test_daily_cap_is_per_user(api, ready_user, fake_llm, settings, other_user):
    settings.AGENT_DAILY_TOKEN_CAP = 1000
    AgentRun.objects.create(user=other_user, entry="ask", input_tokens=5000)
    fake_llm.script = [_final("mine")]
    assert _advise(api)["engine"] == "llm"


@pytest.mark.django_db
def test_daily_cost_cap(api, ready_user, fake_llm, settings, user):
    settings.AGENT_DAILY_TOKEN_CAP = 0
    settings.AGENT_DAILY_COST_CAP_USD = 0.01
    AgentRun.objects.create(user=user, entry="ask", cost_usd=Decimal("0.02"))
    fake_llm.script = [_final()]
    assert _advise(api)["fallback"] == "daily_cap"


@pytest.mark.django_db
def test_global_cost_cap(api, ready_user, fake_llm, settings):
    settings.AGENT_GLOBAL_DAILY_COST_CAP_USD = 0.0001
    usage = {"input_tokens": 1000, "output_tokens": 1000, "total_tokens": 2000}
    fake_llm.script = [_final(usage=usage), _final()]
    assert _advise(api)["engine"] == "llm"  # spends ≈ $0.00075
    assert _advise(api)["fallback"] == "global_cap"


@pytest.mark.django_db
def test_llm_categorize_is_metered(api, user, fake_llm, agent_on, settings, category):
    settings.OPENAI_API_KEY = "test-key"
    target = category("Groceries")
    fake_llm.script = [AIMessage(content=json.dumps({"category_id": target.id, "confidence": 0.8}))]
    res = api.post("/api/agent/categorize/", {"title": "zxqv unknown shop", "txn_type": "expense", "use_llm": True}, format="json")
    assert res.status_code == 200
    run = AgentRun.objects.get()
    assert (run.entry, run.engine, run.llm_calls) == ("categorize", "llm", 1)
