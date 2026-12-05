from datetime import date

from actlog import log_event
from django.db import transaction

from apps.dues.models import Cheque
from apps.dues.services import parties as party_services
from apps.ledger.models import Currency
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import AppError, ConflictError, ResourceNotFoundError
from apps.utils.money import positive_money

# Statuses after which money will never move for this cheque.
DEAD_STATUSES = frozenset({Cheque.Status.REJECTED, Cheque.Status.BOUNCED, Cheque.Status.RETURNED})
# Statuses that mean the cheque is still outstanding (reminders, upcoming lists, agent).
OPEN_STATUSES = frozenset({Cheque.Status.IN_PROGRESS, Cheque.Status.AT_BANK, Cheque.Status.PENDING})


def _not_found() -> ResourceNotFoundError:
    return ResourceNotFoundError(detail="Cheque not found.", code=error_codes.CHEQUE_NOT_FOUND)


def _resolve_counterparty(*, user, party_id, party_name: str, currency: str):
    if party_id:
        counterparty = party_services.get_party(user=user, party_id=party_id)
        return counterparty, (party_name or counterparty.name)
    if (party_name or "").strip():
        counterparty = party_services.ensure_party_name(user=user, name=party_name, currency=currency)
        return counterparty, counterparty.name
    return None, ""


def create_cheque(
    *,
    user,
    amount,
    currency: str,
    due_date: date,
    direction: str,
    party_id: int | None = None,
    party_name: str = "",
    bank_label: str = "",
    cheque_number: str = "",
    status: str = Cheque.Status.IN_PROGRESS,
    note: str = "",
) -> Cheque:
    amount = positive_money(amount)
    if direction not in Cheque.Direction.values:
        raise AppError("Invalid cheque direction.", code=error_codes.INVALID_DIRECTION)
    if status not in Cheque.Status.values:
        raise AppError("Invalid cheque status.", code=error_codes.INVALID_CHEQUE_STATUS)
    if currency not in Currency.values:
        raise AppError("Unsupported currency.", code=error_codes.VALIDATION_ERROR)
    counterparty, label = _resolve_counterparty(user=user, party_id=party_id, party_name=party_name, currency=currency)
    cheque = Cheque.objects.create(
        user=user,
        amount=amount,
        currency=currency,
        due_date=due_date,
        direction=direction,
        party=label[:120],
        counterparty=counterparty,
        bank_label=bank_label or "",
        cheque_number=cheque_number or "",
        status=status,
        note=note or "",
    )
    log_event(audit_constants.DUES_CHEQUE_CREATED, user=user, metadata={"cheque_id": cheque.id})
    return cheque


def get_cheque(*, user, cheque_id: int) -> Cheque:
    cheque = Cheque.objects.filter(id=cheque_id, user=user).select_related("counterparty").first()
    if cheque is None:
        raise _not_found()
    return cheque


def list_cheques(*, user, filters: dict | None = None):
    filters = filters or {}
    qs = Cheque.objects.filter(user=user).select_related("counterparty").order_by("due_date", "id")
    if filters.get("status"):
        qs = qs.filter(status=filters["status"])
    if filters.get("direction"):
        qs = qs.filter(direction=filters["direction"])
    if filters.get("due_from"):
        qs = qs.filter(due_date__gte=filters["due_from"])
    if filters.get("due_to"):
        qs = qs.filter(due_date__lte=filters["due_to"])
    if filters.get("open_only"):
        qs = qs.filter(status__in=OPEN_STATUSES)
    return qs


@transaction.atomic
def update_cheque(*, user, cheque_id: int, **fields) -> Cheque:
    cheque = Cheque.objects.select_for_update().filter(id=cheque_id, user=user).first()
    if cheque is None:
        raise _not_found()
    changed = []
    if cheque.linked_transaction_id and any(
        fields.get(k) is not None for k in ("amount", "currency", "direction")
    ):
        raise ConflictError(
            detail="Unlink the cash transaction before changing amount, currency or direction.",
            code=error_codes.CHEQUE_ALREADY_LINKED,
        )
    if fields.get("amount") is not None:
        cheque.amount = positive_money(fields["amount"])
        changed.append("amount")
    if fields.get("currency") is not None:
        if fields["currency"] not in Currency.values:
            raise AppError("Unsupported currency.", code=error_codes.VALIDATION_ERROR)
        cheque.currency = fields["currency"]
        changed.append("currency")
    if fields.get("direction") is not None:
        if fields["direction"] not in Cheque.Direction.values:
            raise AppError("Invalid cheque direction.", code=error_codes.INVALID_DIRECTION)
        cheque.direction = fields["direction"]
        changed.append("direction")
    for key in ("due_date", "bank_label", "cheque_number", "note"):
        if fields.get(key) is not None:
            setattr(cheque, key, fields[key])
            changed.append(key)
    if "party_id" in fields or fields.get("party_name"):
        counterparty, label = _resolve_counterparty(
            user=user,
            party_id=fields.get("party_id"),
            party_name=fields.get("party_name") or "",
            currency=cheque.currency,
        )
        cheque.counterparty = counterparty
        cheque.party = label[:120]
        changed += ["counterparty", "party"]
    if changed:
        cheque.save(update_fields=[*dict.fromkeys(changed), "updated_at"])
        log_event(audit_constants.DUES_CHEQUE_UPDATED, user=user, metadata={"cheque_id": cheque.id, "fields": changed})
    return cheque


def update_cheque_status(*, user, cheque_id: int, status: str) -> Cheque:
    if status not in Cheque.Status.values:
        raise AppError("Invalid cheque status.", code=error_codes.INVALID_CHEQUE_STATUS)
    with transaction.atomic():
        cheque = Cheque.objects.select_for_update().filter(id=cheque_id, user=user).first()
        if cheque is None:
            raise _not_found()
        previous = cheque.status
        if previous != status:
            cheque.status = status
            cheque.save(update_fields=["status", "updated_at"])
    if previous != status:
        log_event(
            audit_constants.DUES_CHEQUE_STATUS_CHANGED,
            user=user,
            metadata={"cheque_id": cheque.id, "from": previous, "to": status},
        )
    return cheque


@transaction.atomic
def delete_cheque(*, user, cheque_id: int, delete_linked_cash: bool = False) -> None:
    cheque = Cheque.objects.select_for_update().filter(id=cheque_id, user=user).first()
    if cheque is None:
        raise _not_found()
    if cheque.linked_transaction_id:
        if not delete_linked_cash:
            raise ConflictError(
                detail="Cheque has a linked cash transaction; pass delete_linked_cash=true or unlink first.",
                code=error_codes.CHEQUE_ALREADY_LINKED,
            )
        from apps.ledger.services import transactions as txn_services

        txn_services.delete_transaction(user=user, txn_id=cheque.linked_transaction_id)
    cid = cheque.id
    cheque.delete()
    log_event(audit_constants.DUES_CHEQUE_DELETED, user=user, metadata={"cheque_id": cid})
