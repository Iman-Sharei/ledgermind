from actlog import log_event
from django.conf import settings
from django.db import transaction

from apps.utils import audit_constants

PROFILE_FIELDS = ("display_name", "locale", "display_currency", "timezone")


@transaction.atomic
def update_profile(*, user, **fields):
    changed = []
    for key in PROFILE_FIELDS:
        if key in fields and fields[key] is not None and getattr(user, key) != fields[key]:
            setattr(user, key, fields[key])
            changed.append(key)
    if changed:
        user.save(update_fields=[*changed, "updated_at"])
        log_event(audit_constants.ACCOUNTS_PROFILE_UPDATED, user=user, metadata={"fields": changed})
    return user


def allowed_locales() -> tuple[str, ...]:
    return tuple(settings.LEDGERMIND_LOCALES)
