"""
Keep agent side-state in sync with the domain:
- RAG memory follows transactions/notes (indexed after commit, forgotten on delete — privacy);
- the cached home strip is dropped whenever money or dues change.
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.agent_ui.models import AgentMemoryChunk
from apps.assets.models import AssetTransaction, NonCashAsset
from apps.budget.models import BudgetLimit
from apps.dues.models import Cheque, InstallmentPlan, Note, Party, Reminder
from apps.ledger.models import AccountBook, Transaction
from apps.ledger.signals import category_changed

logger = logging.getLogger(__name__)

_TXN_SOURCES = [AgentMemoryChunk.SourceType.TXN_TITLE, AgentMemoryChunk.SourceType.TXN_NOTE]
_NOTE_SOURCES = [AgentMemoryChunk.SourceType.USER_NOTE]


def _invalidate(user_id) -> None:
    from apps.agent_ui.services.advisor import invalidate_strip

    if user_id:
        invalidate_strip(user_id)


def _enqueue_index(kind: str, pk: int) -> None:
    if not settings.AGENT_ENABLED:
        return

    def _run():
        from apps.agent_ui.tasks import index_memory_source, index_once_key
        from apps.utils.tasks_runtime import once_per_window

        # one queued job per row: the job reads the row when it runs, so later saves are covered by it
        if not once_per_window(index_once_key(kind, pk), 300):
            return
        try:
            index_memory_source.delay(kind, pk)
        except Exception:  # broker down must never fail the user's write
            logger.exception("Could not enqueue memory indexing for %s:%s", kind, pk)

    transaction.on_commit(_run)


@receiver(post_save, sender=Transaction, dispatch_uid="agent_txn_saved")
def _txn_saved(sender, instance, **kwargs):
    _invalidate(instance.user_id)
    if instance.title or instance.note:
        _enqueue_index("transaction", instance.id)


@receiver(post_delete, sender=Transaction, dispatch_uid="agent_txn_deleted")
def _txn_deleted(sender, instance, **kwargs):
    _invalidate(instance.user_id)
    AgentMemoryChunk.objects.filter(user_id=instance.user_id, source_type__in=_TXN_SOURCES, source_id=instance.id).delete()


@receiver(post_save, sender=Note, dispatch_uid="agent_note_saved")
def _note_saved(sender, instance, **kwargs):
    _invalidate(instance.user_id)
    _enqueue_index("note", instance.id)


@receiver(post_delete, sender=Note, dispatch_uid="agent_note_deleted")
def _note_deleted(sender, instance, **kwargs):
    _invalidate(instance.user_id)
    AgentMemoryChunk.objects.filter(user_id=instance.user_id, source_type__in=_NOTE_SOURCES, source_id=instance.id).delete()


def _strip_only(sender, instance, **kwargs):
    _invalidate(getattr(instance, "user_id", None))


for _model in (AccountBook, Cheque, InstallmentPlan, Party, Reminder, BudgetLimit, NonCashAsset, AssetTransaction):
    post_save.connect(_strip_only, sender=_model, dispatch_uid=f"agent_strip_save_{_model.__name__}")
    post_delete.connect(_strip_only, sender=_model, dispatch_uid=f"agent_strip_delete_{_model.__name__}")


@receiver(category_changed, dispatch_uid="agent_category_corrected")
def _category_corrected(sender, user, transaction, from_category_id, to_category_id, **kwargs):
    from apps.agent_ui.services.learning import record_category_correction

    record_category_correction(
        user=user, title=transaction.title, txn_type=transaction.type, from_category_id=from_category_id, to_category_id=to_category_id
    )
