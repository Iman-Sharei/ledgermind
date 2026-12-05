from actlog import log_event
from django.db import IntegrityError, transaction

from apps.dues.models import Party
from apps.ledger.models import Currency
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import AppError, ConflictError, ResourceNotFoundError


def get_party(*, user, party_id: int) -> Party:
    party = Party.objects.filter(id=party_id, user=user).first()
    if party is None:
        raise ResourceNotFoundError(detail="Party not found.", code=error_codes.PARTY_NOT_FOUND)
    return party


def list_parties(*, user):
    return Party.objects.filter(user=user).order_by("name")


def _clean_name(name: str) -> str:
    name = (name or "").strip()
    if not name:
        raise AppError("Party name is required.", code=error_codes.PARTY_NAME_REQUIRED)
    return name[:120]


def _ensure_unique_name(*, user, name: str, exclude_id=None) -> None:
    qs = Party.objects.filter(user=user, name__iexact=name)
    if exclude_id:
        qs = qs.exclude(id=exclude_id)
    if qs.exists():
        raise ConflictError(detail="A party with this name already exists.", code=error_codes.PARTY_EXISTS)


def _validate_currency(currency: str) -> str:
    if currency not in Currency.values:
        raise AppError("Unsupported currency.", code=error_codes.VALIDATION_ERROR)
    return currency


def create_party(*, user, name: str, icon: str = "", note: str = "", currency: str = Currency.AMD) -> Party:
    name = _clean_name(name)
    _ensure_unique_name(user=user, name=name)
    try:
        with transaction.atomic():
            party = Party.objects.create(
                user=user, name=name, icon=icon or "", note=note or "", currency=_validate_currency(currency)
            )
    except IntegrityError as exc:
        raise ConflictError(detail="A party with this name already exists.", code=error_codes.PARTY_EXISTS) from exc
    log_event(audit_constants.DUES_PARTY_CREATED, user=user, metadata={"party_id": party.id})
    return party


@transaction.atomic
def update_party(*, user, party_id: int, **fields) -> Party:
    party = Party.objects.select_for_update().filter(id=party_id, user=user).first()
    if party is None:
        raise ResourceNotFoundError(detail="Party not found.", code=error_codes.PARTY_NOT_FOUND)
    changed = []
    if fields.get("name") is not None:
        name = _clean_name(fields["name"])
        if name != party.name:
            _ensure_unique_name(user=user, name=name, exclude_id=party.id)
            party.name = name
            changed.append("name")
    for key in ("icon", "note"):
        if fields.get(key) is not None and getattr(party, key) != fields[key]:
            setattr(party, key, fields[key])
            changed.append(key)
    if fields.get("currency") is not None and fields["currency"] != party.currency:
        if party.balance != 0:
            raise ConflictError(
                detail="Settle the party before changing its currency.", code=error_codes.PARTY_HAS_BALANCE
            )
        party.currency = _validate_currency(fields["currency"])
        changed.append("currency")
    if changed:
        try:
            with transaction.atomic():
                party.save(update_fields=[*changed, "updated_at"])
        except IntegrityError as exc:
            raise ConflictError(detail="A party with this name already exists.", code=error_codes.PARTY_EXISTS) from exc
        log_event(audit_constants.DUES_PARTY_UPDATED, user=user, metadata={"party_id": party.id, "fields": changed})
    return party


@transaction.atomic
def delete_party(*, user, party_id: int) -> None:
    """Only settled parties can be deleted; history keeps the money movements (party → NULL)."""
    party = Party.objects.select_for_update().filter(id=party_id, user=user).first()
    if party is None:
        raise ResourceNotFoundError(detail="Party not found.", code=error_codes.PARTY_NOT_FOUND)
    if party.balance != 0:
        raise ConflictError(detail="Settle the party before deleting it.", code=error_codes.PARTY_HAS_BALANCE)
    pid = party.id
    party.delete()
    log_event(audit_constants.DUES_PARTY_DELETED, user=user, metadata={"party_id": pid})


def ensure_party_name(*, user, name: str, currency: str | None = None) -> Party:
    """Find a party by case-insensitive name or create it (documents typed with a free-text name)."""
    name = _clean_name(name)
    party = Party.objects.filter(user=user, name__iexact=name).order_by("id").first()
    if party is not None:
        return party
    return create_party(user=user, name=name, currency=currency if currency in Currency.values else Currency.AMD)
