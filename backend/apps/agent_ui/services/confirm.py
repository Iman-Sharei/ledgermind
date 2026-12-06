"""Human-in-the-loop: apply selected actions of a suggestion atomically (all or nothing)."""

from __future__ import annotations

from actlog import log_event
from django.db import transaction
from django.utils import timezone

from apps.agent_ui.models import AgentEpisode, AgentSuggestion
from apps.agent_ui.services.actions import apply_action
from apps.agent_ui.services.advisor import invalidate_strip
from apps.agent_ui.services.insights import close_insight_alerts
from apps.agent_ui.services.learning import record_category_correction
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import BusinessRuleViolationError, ConflictError, ResourceNotFoundError

CONFIRMABLE = (AgentSuggestion.Status.PENDING, AgentSuggestion.Status.ACCEPTED)


def _lock(*, user, suggestion_id: int) -> AgentSuggestion:
    obj = AgentSuggestion.objects.select_for_update().filter(id=suggestion_id, user=user).first()
    if obj is None:
        raise ResourceNotFoundError(detail="Suggestion not found.", code=error_codes.AGENT_SUGGESTION_NOT_FOUND)
    return obj


def _expire_if_stale(*, user, suggestion_id: int) -> None:
    """Persist EXPIRED in its own transaction so the 409 that follows does not roll it back."""
    with transaction.atomic():
        obj = _lock(user=user, suggestion_id=suggestion_id)
        stale = obj.status in CONFIRMABLE and obj.expires_at is not None and obj.expires_at < timezone.now()
        if stale:
            obj.status = AgentSuggestion.Status.EXPIRED
            obj.save(update_fields=["status", "updated_at"])
    if stale:
        raise ConflictError(detail="Suggestion expired; ask again for fresh numbers.", code=error_codes.AGENT_SUGGESTION_EXPIRED)


def _select(actions: list, *, action_indexes: list[int] | None, action_types: list[str] | None) -> list[int]:
    indexes = list(range(len(actions)))
    if action_indexes is not None:
        bad = [i for i in action_indexes if not 0 <= i < len(actions)]
        if bad:
            raise BusinessRuleViolationError(detail=f"Unknown action index: {bad}", code=error_codes.AGENT_INVALID_ACTION)
        indexes = sorted(set(action_indexes))
    if action_types:
        wanted = set(action_types)
        indexes = [i for i in indexes if actions[i].get("type") in wanted]
    return indexes


def _learn_category_override(*, user, action: dict, override: dict | None) -> None:
    """The user picked another category for a draft before confirming: the categorizer learns it like an edit."""
    if action.get("type") != "create_transaction" or not override or "category_id" not in override:
        return
    payload = {**(action.get("payload") or {}), **override}
    record_category_correction(
        user=user,
        title=payload.get("title") or "",
        txn_type=payload.get("type") or "",
        from_category_id=(action.get("payload") or {}).get("category_id"),
        to_category_id=override["category_id"],
    )


def confirm_suggestion(
    *,
    user,
    suggestion_id: int,
    action_types: list[str] | None = None,
    action_indexes: list[int] | None = None,
    overrides: dict | None = None,
) -> dict:
    _expire_if_stale(user=user, suggestion_id=suggestion_id)
    filtered = action_types is not None or action_indexes is not None
    with transaction.atomic():
        suggestion = _lock(user=user, suggestion_id=suggestion_id)
        if suggestion.status not in CONFIRMABLE:
            raise ConflictError(detail="Suggestion is not confirmable.", code=error_codes.AGENT_SUGGESTION_NOT_CONFIRMABLE)
        actions = suggestion.proposed_actions or []
        selected = _select(actions, action_indexes=action_indexes, action_types=action_types)
        if filtered and actions and not selected:
            raise BusinessRuleViolationError(detail="No proposed action matches the selection.", code=error_codes.AGENT_NO_ACTIONS_SELECTED)
        writes = [i for i in selected if actions[i].get("side_effect", True)]
        if (suggestion.response_json or {}).get("exclusive") and len(writes) > 1:
            raise BusinessRuleViolationError(
                detail="These actions are alternatives; confirm one of them.", code=error_codes.AGENT_ALTERNATIVE_ACTIONS
            )
        try:
            overrides = {int(k): v for k, v in (overrides or {}).items() if isinstance(v, dict)}
        except (TypeError, ValueError) as exc:
            raise BusinessRuleViolationError(detail="Override keys must be action indexes.", code=error_codes.AGENT_INVALID_ACTION) from exc
        stray = set(overrides) - set(selected)
        if stray:
            raise BusinessRuleViolationError(detail=f"Overrides for unselected actions: {sorted(stray)}", code=error_codes.AGENT_INVALID_ACTION)

        # Any domain error below rolls back every action of this confirmation.
        results = [{"index": i, **apply_action(user, actions[i], overrides.get(i))} for i in selected]
        for i in selected:
            _learn_category_override(user=user, action=actions[i], override=overrides.get(i))

        suggestion.status = AgentSuggestion.Status.CONFIRMED
        suggestion.applied_results = results
        suggestion.save(update_fields=["status", "applied_results", "updated_at"])
        AgentEpisode.objects.create(user=user, suggestion=suggestion, feedback=AgentEpisode.Feedback.ACCEPT, user_note="confirmed")

    for r in results:
        log_event(
            audit_constants.AGENT_ACTION_APPLIED,
            user=user,
            metadata={"suggestion_id": suggestion.id, "type": r["type"], "index": r["index"], "overridden": sorted(overrides.get(r["index"], {}))},
        )
    log_event(
        audit_constants.AGENT_SUGGESTION_CONFIRMED,
        user=user,
        metadata={"suggestion_id": suggestion.id, "applied": len(results)},
    )
    close_insight_alerts(user=user, suggestion_id=suggestion.id)
    invalidate_strip(user.id)
    return {"suggestion_id": suggestion.id, "status": suggestion.status, "results": results}


def feedback_suggestion(*, user, suggestion_id: int, action: str, note: str = "") -> dict:
    if action not in AgentEpisode.Feedback.values:
        raise BusinessRuleViolationError(detail="feedback must be accept or dismiss", code=error_codes.VALIDATION_ERROR)
    with transaction.atomic():
        suggestion = _lock(user=user, suggestion_id=suggestion_id)
        if suggestion.status in (AgentSuggestion.Status.CONFIRMED, AgentSuggestion.Status.EXPIRED):
            raise ConflictError(detail="Suggestion is already closed.", code=error_codes.AGENT_SUGGESTION_NOT_CONFIRMABLE)
        suggestion.status = AgentSuggestion.Status.ACCEPTED if action == AgentEpisode.Feedback.ACCEPT else AgentSuggestion.Status.DISMISSED
        suggestion.save(update_fields=["status", "updated_at"])
        AgentEpisode.objects.create(user=user, suggestion=suggestion, feedback=action, user_note=(note or "")[:2000])
    log_event(
        audit_constants.AGENT_SUGGESTION_FEEDBACK,
        user=user,
        metadata={"suggestion_id": suggestion.id, "feedback": action},
    )
    close_insight_alerts(user=user, suggestion_id=suggestion.id)
    invalidate_strip(user.id)
    return {"suggestion_id": suggestion.id, "status": suggestion.status, "feedback": action}
