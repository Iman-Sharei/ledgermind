"""Agent use cases: ask (router), advise, record-from-text, budget plan, categorize, home strip, history, profile.

Every write the agent proposes is stored as a pending suggestion; only the user's confirm applies it.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from actlog import log_event
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.agent_ui.models import AgentSuggestion
from apps.agent_ui.services.actions import normalize_actions
from apps.agent_ui.services.budget_planner import plan_actions, plan_summary, propose_budget_plan
from apps.agent_ui.services.categorizer import suggest_categories
from apps.agent_ui.services.graph import prompt_version, run_assistant
from apps.agent_ui.services.guardrails import assert_agent_enabled, enforce_rate_limit, one_run_per_user, strip_pii, user_message
from apps.agent_ui.services.i18n import resolve_locale, t
from apps.agent_ui.services.profile_builder import get_or_build_profile
from apps.agent_ui.services.runs import agent_run
from apps.billing.services.subscriptions import require_feature
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import ResourceNotFoundError

logger = logging.getLogger(__name__)

PROVIDER = "langgraph+langchain"


def strip_cache_key(user_id: int) -> str:
    return f"agent:strip:{user_id}"


def invalidate_strip(user_id: int) -> None:
    cache.delete(strip_cache_key(user_id))


def _expiry():
    return timezone.now() + timedelta(hours=settings.AGENT_SUGGESTION_TTL_HOURS)


_KIND_BY_ROUTE = {
    "record": AgentSuggestion.Kind.CAPTURE,
    "budget": AgentSuggestion.Kind.BUDGET_PLAN,
    "advise": AgentSuggestion.Kind.ADVICE,
    "ask": AgentSuggestion.Kind.ADVICE,
}


def _thread_history(*, user, thread_id: str | None) -> list[dict]:
    if not thread_id:
        return []
    rows = AgentSuggestion.objects.filter(user=user, thread_id=thread_id).order_by("-created_at")[:3]
    return [
        {
            "message": r.message,
            "summary": (r.response_json or {}).get("summary", ""),
            # a draft still waiting for the amount: the next short reply with a number completes it
            "awaiting": "amount" if "amount" in ((r.response_json or {}).get("numbers_cited") or {}).get("needs", []) else "",
        }
        for r in reversed(list(rows))
    ]


def _persist(*, user, kind: str, message: str, response: dict, actions: list, locale: str, **extra) -> AgentSuggestion:
    obj = AgentSuggestion.objects.create(
        user=user,
        kind=kind,
        message=message,
        response_json=response,
        proposed_actions=actions,
        locale=locale,
        expires_at=_expiry(),
        **extra,
    )
    log_event(
        audit_constants.AGENT_SUGGESTION_CREATED,
        user=user,
        metadata={"suggestion_id": obj.id, "kind": kind, "actions": len(actions)},
    )
    return obj


def _run(
    *,
    user,
    message: str,
    entry: str,
    route: str | None = None,
    max_len: int = 4000,
    intent=None,
    amount=None,
    currency=None,
    term_months=None,
    account_id=None,
    context=None,
    thread_id=None,
    locale=None,
) -> AgentSuggestion:
    """One pass through the assistant graph → one pending suggestion (nothing applied yet) + its AgentRun."""
    with one_run_per_user(user_id=user.id), agent_run(user=user, entry=entry) as meter:
        return _run_metered(
            meter,
            user=user,
            message=message,
            entry=entry,
            route=route,
            max_len=max_len,
            intent=intent,
            amount=amount,
            currency=currency,
            term_months=term_months,
            account_id=account_id,
            context=context,
            thread_id=thread_id,
            locale=locale,
        )


def _run_metered(meter, *, user, message, entry, route, max_len, intent, amount, currency, term_months, account_id, context, thread_id, locale):
    clean = user_message(message, max_len=max_len, user_id=user.id)
    locale = resolve_locale(user, locale)
    state = run_assistant(
        user=user,
        message=clean,
        route=route,
        entry=entry,
        intent=intent,
        amount=str(amount) if amount is not None else None,
        currency=currency,
        term_months=term_months,
        account_id=account_id,
        context=context,
        thread_id=thread_id,
        history=_thread_history(user=user, thread_id=thread_id),
        locale=locale,
    )
    s = state.get("suggestion") or {}
    route = state.get("route") or "advise"
    response = {
        "summary": strip_pii(str(s.get("summary") or "")),
        "rationale": strip_pii(str(s.get("rationale") or "")),
        "numbers_cited": s.get("numbers_cited") or {},
        "engine": s.get("engine", "rules"),
        "route": route,
        "prompt_version": prompt_version(),
        "fallback": meter.fallback_for(s.get("engine", "rules")),
    }
    default_intent = AgentSuggestion.Intent.SPEND if route == "record" else AgentSuggestion.Intent.GENERAL
    obj = _persist(
        user=user,
        kind=_KIND_BY_ROUTE[route],
        message=clean,
        response=response,
        actions=s.get("proposed_actions") or [],
        locale=locale,
        intent=state.get("intent") or default_intent,
        affordability=s.get("affordability") or AgentSuggestion.Affordability.UNKNOWN,
        risk_level=str(s.get("risk_level") or "medium")[:16],
        thread_id=state.get("thread_id") or "",
        profile_months_used=int(s.get("profile_months_used") or 0),
    )
    meter.finish(route=route, engine=response["engine"], suggestion=obj, prompt_version=response["prompt_version"])
    return obj


def ask(*, user, message: str, thread_id=None, locale=None, account_id=None, currency=None, year=None, month=None) -> AgentSuggestion:
    """'Ask LedgerMind': the router decides — record what the user describes, advise, plan budgets or answer."""
    assert_agent_enabled()
    enforce_rate_limit(user_id=user.id)
    require_feature(user, "agent")
    context = {k: v for k, v in {"year": year, "month": month, "currency": currency}.items() if v}
    return _run(
        user=user, message=message, entry="ask", thread_id=thread_id, locale=locale, account_id=account_id, currency=currency, context=context
    )


def advise(*, user, message: str, intent=None, amount=None, currency=None, term_months=None, thread_id=None, locale=None) -> AgentSuggestion:
    assert_agent_enabled()
    enforce_rate_limit(user_id=user.id)
    require_feature(user, "agent")
    return _run(
        user=user,
        message=message,
        entry="advise",
        route="advise",
        intent=intent,
        amount=amount,
        currency=currency,
        term_months=term_months,
        thread_id=thread_id,
        locale=locale,
    )


def capture_transaction(*, user, text: str, account_id: int | None = None, currency: str | None = None, locale=None) -> AgentSuggestion:
    """Typed text → draft transaction ('coffee 1500 AMD yesterday'); recorded only when the user confirms."""
    assert_agent_enabled()
    enforce_rate_limit(user_id=user.id)
    require_feature(user, "agent")
    return _run(user=user, message=text, entry="capture", route="record", max_len=1000, account_id=account_id, currency=currency, locale=locale)


def budget_plan_suggestion(*, user, year=None, month=None, savings_pct: int = 10, locale=None) -> AgentSuggestion:
    assert_agent_enabled()
    enforce_rate_limit(user_id=user.id)
    require_feature(user, "agent")
    locale = resolve_locale(user, locale)
    plan = propose_budget_plan(user=user, year=year, month=month, savings_pct=savings_pct)
    return _persist(
        user=user,
        kind=AgentSuggestion.Kind.BUDGET_PLAN,
        message="",
        response={"summary": plan_summary(plan, locale), "rationale": "", "numbers_cited": plan, "engine": "rules", "route": "budget"},
        actions=normalize_actions(user, plan_actions(plan, locale)),
        locale=locale,
    )


def categorize(*, user, title: str, txn_type: str, limit: int = 3, use_llm: bool = False) -> list[dict]:
    assert_agent_enabled()
    if use_llm:  # deterministic suggestions stay free; only the model call is the Plus "agent"
        enforce_rate_limit(user_id=user.id)
        require_feature(user, "agent")
    if not use_llm:
        return suggest_categories(user=user, title=user_message(title, max_len=200, user_id=user.id), txn_type=txn_type, limit=limit)
    with agent_run(user=user, entry="categorize") as meter:
        rows = suggest_categories(user=user, title=user_message(title, max_len=200, user_id=user.id), txn_type=txn_type, limit=limit, use_llm=True)
        engine = "llm" if any(r["source"] == "llm" for r in rows) else "rules"
        meter.finish(route="categorize", engine=engine, prompt_version=prompt_version())
    return rows


# ---------------------------------------------------------------- read side


def get_suggestion(*, user, suggestion_id: int) -> AgentSuggestion:
    obj = AgentSuggestion.objects.filter(id=suggestion_id, user=user).first()
    if obj is None:
        raise ResourceNotFoundError(detail="Suggestion not found.", code=error_codes.AGENT_SUGGESTION_NOT_FOUND)
    return obj


def list_suggestions(*, user, status: str | None = None, kind: str | None = None):
    qs = AgentSuggestion.objects.filter(user=user)
    if status:
        qs = qs.filter(status=status)
    if kind:
        qs = qs.filter(kind=kind)
    return qs.order_by("-created_at")


def suggestion_payload(obj: AgentSuggestion) -> dict:
    data = dict(obj.response_json or {})
    return {
        **data,
        "id": obj.id,
        "kind": obj.kind,
        "intent": obj.intent,
        "summary": data.get("summary") or "",
        "rationale": data.get("rationale") or "",
        "numbers_cited": data.get("numbers_cited") or {},
        "affordability": obj.affordability,
        "risk_level": obj.risk_level,
        "status": obj.status,
        "proposed_actions": obj.proposed_actions or [],
        "applied_results": obj.applied_results or [],
        "thread_id": obj.thread_id,
        "profile_months_used": obj.profile_months_used,
        "insight_key": obj.insight_key,
        "locale": obj.locale,
        "expires_at": obj.expires_at.isoformat() if obj.expires_at else None,
        "created_at": obj.created_at.isoformat() if obj.created_at else None,
    }


def _disabled_strip() -> dict:
    return {
        "enabled": False,
        "provider": None,
        "suggestion": None,
        "popup_available": False,
        "profile_ready": False,
        "months_covered": 0,
        "suggestion_id": None,
        "kind": None,
    }


def strip_suggestion(*, user, locale=None) -> dict:
    """Home strip card. Insights first (they need no profile), else cached/reused advice. Never 4xx/5xx."""
    if not settings.AGENT_ENABLED:
        return _disabled_strip()
    locale = resolve_locale(user, locale)
    key = strip_cache_key(user.id)
    cached = cache.get(key)
    if cached is not None and cached.get("locale") == locale:
        return cached

    from apps.agent_ui.services.insights import refresh_insights

    profile = get_or_build_profile(user=user)
    base = {
        "enabled": True,
        "provider": PROVIDER,
        "locale": locale,
        "profile_ready": profile.ready,
        "months_covered": profile.months_covered,
    }
    try:
        insights = refresh_insights(user=user, locale=locale)
    except Exception:  # a detector bug must not take the home screen down
        logger.exception("Insight refresh failed")
        insights = []

    obj = insights[0] if insights else None
    if obj is None and profile.ready:
        reuse_since = timezone.now() - timedelta(hours=settings.AGENT_STRIP_REUSE_HOURS)
        obj = (
            AgentSuggestion.objects.filter(
                user=user,
                kind=AgentSuggestion.Kind.ADVICE,
                status=AgentSuggestion.Status.PENDING,
                message=t("strip_prompt", locale),
                created_at__gte=reuse_since,
            )
            .order_by("-created_at")
            .first()
        )
        if obj is None:
            try:
                obj = _run(
                    user=user, message=t("strip_prompt", locale), entry="strip", route="advise", intent=AgentSuggestion.Intent.GENERAL, locale=locale
                )
            except Exception:
                logger.exception("Strip advice generation failed")
                obj = None

    if obj is None:
        payload = {
            **base,
            "suggestion": t("learning_short", locale) if not profile.ready else None,
            "popup_available": False,
            "suggestion_id": None,
            "kind": None,
            "insights_count": 0,
        }
    else:
        payload = {
            **base,
            "suggestion": (obj.response_json or {}).get("summary"),
            "popup_available": True,
            "suggestion_id": obj.id,
            "kind": obj.kind,
            "affordability": obj.affordability,
            "risk_level": obj.risk_level,
            "severity": (obj.response_json or {}).get("severity"),
            "actions_count": len(obj.proposed_actions or []),
            "insights_count": len(insights),
        }
    cache.set(key, payload, timeout=settings.AGENT_STRIP_CACHE_TTL_SECONDS)
    return payload


def profile_status(*, user) -> dict:
    profile = get_or_build_profile(user=user)
    return {
        "ready": profile.ready,
        "months_covered": profile.months_covered,
        "window_start": profile.window_start.isoformat() if profile.window_start else None,
        "window_end": profile.window_end.isoformat() if profile.window_end else None,
        "computed_at": profile.computed_at.isoformat() if profile.computed_at else None,
        "profile": profile.profile_json,
    }


def expire_stale_suggestions() -> int:
    return AgentSuggestion.objects.filter(
        status__in=[AgentSuggestion.Status.PENDING, AgentSuggestion.Status.ACCEPTED],
        expires_at__lt=timezone.now(),
    ).update(status=AgentSuggestion.Status.EXPIRED, updated_at=timezone.now())


def budget_rules_payload(*, user, locale: str | None = None, year: int | None = None, month: int | None = None) -> dict:
    """Settings touchpoint: how the user's budgets work right now (read-only, deterministic)."""
    from apps.agent_ui.services import answers

    today = timezone.localdate()
    locale = resolve_locale(user, locale)
    year, month = year or today.year, month or today.month
    info = answers.budget_rules(user=user, locale=locale, year=year, month=month)
    summary = answers.budget_answer(user=user, locale=locale, year=year, month=month)["summary"]
    return {**info, "summary": summary}
