"""
Data retention (ADR 0006): a daily job deletes what is past its window, in batches (no long table locks).

Windows are days; 0 keeps forever. Confirmed / undone agent suggestions are kept as long as the audit log
(they record what the agent changed); open or closed-without-effect ones go sooner.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from actlog import log_event
from django.conf import settings
from django.utils import timezone

from apps.utils import audit_constants

logger = logging.getLogger(__name__)

BATCH = 1000


def _purge(qs, *, batch: int = BATCH) -> int:
    """Delete in id batches so one run never holds a huge delete transaction."""
    total = 0
    while True:
        ids = list(qs.values_list("id", flat=True)[:batch])
        if not ids:
            return total
        total += qs.model.objects.filter(id__in=ids).delete()[1].get(qs.model._meta.label, 0)


def _cutoff(days: int):
    return timezone.now() - timedelta(days=days) if days > 0 else None


def purge_expired_data(*, batch: int = BATCH) -> dict:
    from actlog.models import ActLog

    from apps.agent_ui.models import AgentEpisode, AgentRun, AgentSuggestion, CategoryCorrection

    done: dict[str, int] = {}
    if cut := _cutoff(settings.AUDIT_LOG_RETENTION_DAYS):
        done["audit_logs"] = _purge(ActLog.objects.filter(created_at__lt=cut), batch=batch)
        done["agent_applied_suggestions"] = _purge(
            AgentSuggestion.objects.filter(updated_at__lt=cut, status__in=[AgentSuggestion.Status.CONFIRMED, AgentSuggestion.Status.UNDONE]),
            batch=batch,
        )
    if cut := _cutoff(settings.AGENT_SUGGESTION_RETENTION_DAYS):
        closed = [AgentSuggestion.Status.EXPIRED, AgentSuggestion.Status.DISMISSED, AgentSuggestion.Status.ACCEPTED]
        done["agent_suggestions"] = _purge(AgentSuggestion.objects.filter(updated_at__lt=cut, status__in=closed), batch=batch)
    if cut := _cutoff(settings.AGENT_EPISODE_RETENTION_DAYS):
        done["agent_episodes"] = _purge(AgentEpisode.objects.filter(created_at__lt=cut), batch=batch)
        done["category_corrections"] = _purge(CategoryCorrection.objects.filter(created_at__lt=cut), batch=batch)
    if cut := _cutoff(settings.AGENT_RUN_RETENTION_DAYS):
        done["agent_runs"] = _purge(AgentRun.objects.filter(created_at__lt=cut), batch=batch)
    done = {k: v for k, v in done.items() if v}
    if done:
        log_event(audit_constants.OPS_RETENTION_PURGED, metadata=done)
        logger.info("retention purge", extra={"fields": done})
    return done
