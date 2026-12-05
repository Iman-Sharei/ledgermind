"""
Undo a confirmed agent suggestion with compensating domain actions (ADR 0005) — never by editing rows behind
the domain services' back, so balances, audit and signals stay consistent.

- Allowed within AGENT_UNDO_WINDOW_HOURS of the confirmation, once; all compensations run in one transaction.
- Each applied action is reversed by its owner service (delete the transaction it created, restore the
  previous category / limit / cheque status, unmark the installment step…). If the user changed the object
  after the confirmation, the undo stops with `agent_undo_conflict` instead of overwriting their edit; an object
  already deleted counts as undone.
- Not reversible: `create_subcategory` (transactions were re-filed one by one) and results recorded before undo
  existed (no previous state) → `agent_undo_unavailable`.
- An undo is negative feedback: it is stored as a dismiss episode, which the learning layer counts.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from actlog import log_event
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.agent_ui.models import AgentEpisode, AgentSuggestion
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import ConflictError, ResourceNotFoundError

EDIT_GRACE = timedelta(seconds=2)  # the confirm itself touches rows a moment after the suggestion is stamped


class _Conflict(Exception):
    pass


def _changed_since(obj, confirmed_at) -> bool:
    return obj.updated_at > confirmed_at + EDIT_GRACE


def _undo_transaction(user, r: dict, confirmed_at) -> dict:
    from apps.ledger.models import Transaction
    from apps.ledger.services import transactions as txn_services

    txn = Transaction.objects.filter(user=user, id=r["transaction_id"]).first()
    if txn is None:
        return {"already_gone": True}
    if _changed_since(txn, confirmed_at):
        raise _Conflict("the transaction was edited after it was recorded")
    txn_services.delete_transaction(user=user, txn_id=txn.id)
    return {"deleted_transaction_id": txn.id}


def _undo_set_category(user, r: dict, confirmed_at) -> dict:
    from apps.ledger.models import Transaction
    from apps.ledger.services import transactions as txn_services

    if "previous_category_id" not in r:
        raise KeyError("previous_category_id")
    txn = Transaction.objects.filter(user=user, id=r["transaction_id"]).first()
    if txn is None:
        return {"already_gone": True}
    if txn.category_id != r["category_id"]:
        raise _Conflict("the category was changed again")
    txn_services.update_expense_income(user=user, txn_id=txn.id, category_id=r["previous_category_id"])
    return {"category_id": r["previous_category_id"]}


def _undo_cheque_status(user, r: dict, confirmed_at) -> dict:
    from apps.dues.models import Cheque
    from apps.dues.services import cheques as cheque_services

    if "previous_status" not in r:
        raise KeyError("previous_status")
    cheque = Cheque.objects.filter(user=user, id=r["cheque_id"]).first()
    if cheque is None:
        return {"already_gone": True}
    if cheque.status != r["status"]:
        raise _Conflict("the cheque status was changed again")
    cheque_services.update_cheque_status(user=user, cheque_id=cheque.id, status=r["previous_status"])
    return {"status": r["previous_status"]}


def _undo_cheque_cash(user, r: dict, confirmed_at) -> dict:
    from apps.dues.models import Cheque
    from apps.dues.services import cash_link

    cheque = Cheque.objects.filter(user=user, id=r["cheque_id"]).first()
    if cheque is None or cheque.linked_transaction_id is None:
        return {"already_gone": True}
    if cheque.linked_transaction_id != r["transaction_id"]:
        raise _Conflict("the cheque is linked to another transaction now")
    cash_link.unlink_cheque_cash(user=user, cheque_id=cheque.id)
    return {"deleted_transaction_id": r["transaction_id"]}


def _undo_installment(user, r: dict, confirmed_at) -> dict:
    from apps.dues.models import InstallmentPlan
    from apps.dues.services import cash_link

    plan = InstallmentPlan.objects.filter(user=user, id=r["plan_id"]).first()
    if plan is None:
        return {"already_gone": True}
    if plan.paid_count != r["paid_count"]:
        raise _Conflict("another installment step was recorded since")
    out = {}
    if r.get("transaction_id"):
        out = _undo_transaction(user, {"transaction_id": r["transaction_id"]}, confirmed_at)
    cash_link.unmark_installment_paid(user=user, plan_id=plan.id)
    return {**out, "paid_count": plan.paid_count - 1}


def _undo_upsert_budget(user, r: dict, confirmed_at) -> dict:
    from apps.budget.models import BudgetLimit
    from apps.budget.services import budget as budget_services

    if "previous_limit" not in r:
        raise KeyError("previous_limit")
    budget = BudgetLimit.objects.filter(user=user, id=r["budget_id"]).first()
    if budget is None:
        return {"already_gone": True}
    if budget.limit_amount != Decimal(r["limit"]):
        raise _Conflict("the limit was changed again")
    if r["previous_limit"] is None:
        budget_services.delete_budget(user=user, budget_id=budget.id)
        return {"deleted_budget_id": budget.id}
    budget_services.upsert_budget(
        user=user,
        category_id=budget.category_id,
        year=budget.year,
        month=budget.month,
        limit_amount=r["previous_limit"],
        currency=budget.currency,
        account_id=budget.account_id,
    )
    return {"limit": r["previous_limit"]}


def _undo_shift_budget(user, r: dict, confirmed_at) -> dict:
    from apps.budget.models import BudgetLimit
    from apps.budget.services import budget as budget_services

    if "amount" not in r:
        raise KeyError("amount")
    limits = dict(BudgetLimit.objects.filter(user=user, id__in=[r["from_budget_id"], r["to_budget_id"]]).values_list("id", "limit_amount"))
    if limits.get(r["from_budget_id"]) != Decimal(r["from_limit"]) or limits.get(r["to_budget_id"]) != Decimal(r["to_limit"]):
        raise _Conflict("one of the limits was changed again")
    budget_services.shift_budget_limit(user=user, from_budget_id=r["to_budget_id"], to_budget_id=r["from_budget_id"], amount=r["amount"])
    return {"shifted_back": r["amount"]}


def _undo_reminder(user, r: dict, confirmed_at) -> dict:
    from apps.dues.models import Reminder
    from apps.dues.services import reminders as reminder_services

    if not Reminder.objects.filter(user=user, id=r["reminder_id"]).exists():
        return {"already_gone": True}
    reminder_services.delete_reminder(user=user, reminder_id=r["reminder_id"])
    return {"deleted_reminder_id": r["reminder_id"]}


def _nothing(user, r: dict, confirmed_at) -> dict:
    return {"applied": False}


COMPENSATORS = {
    "create_transaction": _undo_transaction,
    "create_transfer": _undo_transaction,
    "set_transaction_category": _undo_set_category,
    "update_cheque_status": _undo_cheque_status,
    "link_cheque_cash": _undo_cheque_cash,
    "pay_installment_cash": _undo_installment,
    "mark_installment_paid": _undo_installment,
    "upsert_budget_limit": _undo_upsert_budget,
    "shift_budget_limit": _undo_shift_budget,
    "create_reminder": _undo_reminder,
    "open_category_drill": _nothing,
    "suggest_link_cash": _nothing,
}


def _unavailable(detail: str) -> ConflictError:
    return ConflictError(detail=detail, code=error_codes.AGENT_UNDO_UNAVAILABLE)


def undo_suggestion(*, user, suggestion_id: int) -> dict:
    from apps.agent_ui.services.advisor import invalidate_strip

    with transaction.atomic():
        suggestion = AgentSuggestion.objects.select_for_update().filter(id=suggestion_id, user=user).first()
        if suggestion is None:
            raise ResourceNotFoundError(detail="Suggestion not found.", code=error_codes.AGENT_SUGGESTION_NOT_FOUND)
        if suggestion.status != AgentSuggestion.Status.CONFIRMED:
            raise _unavailable("Only a confirmed suggestion can be undone.")
        confirmed_at = suggestion.updated_at
        if timezone.now() - confirmed_at > timedelta(hours=settings.AGENT_UNDO_WINDOW_HOURS):
            raise _unavailable("It is too late to undo this; change the records directly.")
        results = list(suggestion.applied_results or [])
        missing = [r.get("type") for r in results if r.get("type") not in COMPENSATORS]
        if missing:
            raise _unavailable(f"These changes cannot be undone automatically: {sorted(set(missing))}")
        undone = []
        for r in reversed(results):  # last applied, first reversed
            try:
                outcome = COMPENSATORS[r["type"]](user, r, confirmed_at)
            except KeyError as exc:
                raise _unavailable("This change was recorded before undo existed.") from exc
            except _Conflict as exc:
                raise ConflictError(detail=f"Cannot undo: {exc}.", code=error_codes.AGENT_UNDO_CONFLICT) from exc
            undone.append({"index": r.get("index"), "type": r["type"], **outcome})
        suggestion.status = AgentSuggestion.Status.UNDONE
        suggestion.applied_results = [{**r, "undone": True} for r in results]
        suggestion.save(update_fields=["status", "applied_results", "updated_at"])
        AgentEpisode.objects.create(user=user, suggestion=suggestion, feedback=AgentEpisode.Feedback.DISMISS, user_note="undone")
    for u in undone:
        log_event(audit_constants.AGENT_ACTION_UNDONE, user=user, metadata={"suggestion_id": suggestion.id, "type": u["type"], "index": u["index"]})
    log_event(audit_constants.AGENT_SUGGESTION_UNDONE, user=user, metadata={"suggestion_id": suggestion.id, "undone": len(undone)})
    invalidate_strip(user.id)
    return {"suggestion_id": suggestion.id, "status": suggestion.status, "results": undone}
