from celery import shared_task

from apps.utils.tasks_runtime import RETRY_IO, single_instance


@shared_task(**RETRY_IO)
@single_instance(ttl=30 * 60)
def refresh_fx_rates() -> int:
    from apps.ledger.services.fx import refresh_rates

    return refresh_rates()
