from celery import shared_task
from django.contrib.auth import get_user_model
from django.core.cache import cache

from apps.agent_ui.services.advisor import expire_stale_suggestions as _expire
from apps.agent_ui.services.insights import alert_insights_all as _alert_insights_all
from apps.agent_ui.services.memory import index_note, index_transaction, reindex_user_memory
from apps.agent_ui.services.profile_builder import build_spend_profile, rebuild_all_profiles
from apps.utils.tasks_runtime import single_instance


@shared_task
def rebuild_spend_profile(user_id: int) -> int | None:
    user = get_user_model().objects.filter(id=user_id).first()
    return build_spend_profile(user=user).id if user else None


@shared_task
@single_instance(ttl=3 * 60 * 60)
def rebuild_all_spend_profiles() -> int:
    return rebuild_all_profiles()


@shared_task
def reindex_agent_memory(user_id: int) -> int:
    user = get_user_model().objects.filter(id=user_id).first()
    return reindex_user_memory(user=user) if user else 0


def index_once_key(kind: str, pk: int) -> str:
    return f"task-once:index:{kind}:{pk}"


@shared_task
def index_memory_source(kind: str, pk: int) -> bool:
    """Embed one transaction/note after commit; a row deleted meanwhile is simply skipped."""
    from apps.dues.models import Note
    from apps.ledger.models import Transaction

    cache.delete(index_once_key(kind, pk))  # a save from now on queues a fresh job

    if kind == "transaction":
        obj = Transaction.objects.select_related("user").filter(id=pk).first()
        if obj is not None:
            index_transaction(obj)
            return True
    elif kind == "note":
        obj = Note.objects.select_related("user").filter(id=pk).first()
        if obj is not None:
            index_note(obj)
            return True
    return False


@shared_task
@single_instance(ttl=30 * 60)
def expire_stale_suggestions() -> int:
    return _expire()


@shared_task
@single_instance(ttl=50 * 60)
def alert_insights_all() -> int:
    """Proactive agent: important new insights → reminders (delivered by dues.deliver_due_reminders)."""
    return _alert_insights_all()
