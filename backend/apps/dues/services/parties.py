from apps.dues.models import Party
from apps.utils.exceptions import AppError, ResourceNotFoundError


def get_party(*, user, party_id: int) -> Party:
    try:
        return Party.objects.get(id=party_id, user=user)
    except Party.DoesNotExist as exc:
        raise ResourceNotFoundError(detail="Party not found.") from exc


def create_party(*, user, name: str, icon: str = "", note: str = "", currency: str = "AMD") -> Party:
    name = name.strip()
    if not name:
        raise AppError("Party name is required.")
    return Party.objects.create(user=user, name=name, icon=icon, note=note, currency=currency)


def update_party(*, user, party_id: int, **fields) -> Party:
    party = get_party(user=user, party_id=party_id)
    for key in ("name", "icon", "note"):
        if key in fields and fields[key] is not None:
            setattr(party, key, fields[key])
    party.save()
    return party


def ensure_party_name(*, user, name: str) -> Party:
    name = name.strip()
    party, _ = Party.objects.get_or_create(user=user, name=name)
    return party
