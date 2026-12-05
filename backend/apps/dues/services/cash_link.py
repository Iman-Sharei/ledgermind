"""
Deep module: optionally attach a cash ledger transaction to an obligation/document.

Invariant: obligations never mutate AccountBook.balance by themselves.
Only this module (via ledger.services.transactions) creates the cash effect.
"""

from __future__ import annotations

from datetime import date

from actlog import log_event
from django.db import transaction
from django.utils import timezone

from apps.dues.models import Cheque, DebtParty, InstallmentPlan
from apps.dues.services.cheques import DEAD_STATUSES
from apps.ledger.models import AccountBook, TransactionType
from apps.ledger.services import transactions as txn_services
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import AppError, ConflictError, ResourceNotFoundError


def _require_same_currency(*, user, account_id: int, currency: str) -> None:
    account = AccountBook.objects.filter(id=account_id, user=user, is_archived=False).first()
    if account is None:
        raise ResourceNotFoundError(detail="Account not found.", code=error_codes.ACCOUNT_NOT_FOUND)
    if account.currency != currency:
        raise AppError(
            f"Account currency {account.currency} does not match document currency {currency}.",
            code=error_codes.CURRENCY_MISMATCH,
        )


def _lock_cheque(*, user, cheque_id: int) -> Cheque:
    cheque = Cheque.objects.select_for_update().filter(id=cheque_id, user=user).first()
    if cheque is None:
        raise ResourceNotFoundError(detail="Cheque not found.", code=error_codes.CHEQUE_NOT_FOUND)
    return cheque


def _lock_plan(*, user, plan_id: int) -> InstallmentPlan:
    plan = InstallmentPlan.objects.select_for_update().filter(id=plan_id, user=user).first()
    if plan is None:
        raise ResourceNotFoundError(detail="Installment plan not found.", code=error_codes.INSTALLMENT_NOT_FOUND)
    return plan


@transaction.atomic
def link_cheque_to_cash(
    *,
    user,
    cheque_id: int,
    account_id: int,
    category_id: int | None = None,
    title: str = "",
    occurred_on: date | None = None,
) -> Cheque:
    cheque = _lock_cheque(user=user, cheque_id=cheque_id)
    if cheque.linked_transaction_id:
        raise ConflictError(detail="Cheque already has a linked cash transaction.", code=error_codes.CHEQUE_ALREADY_LINKED)
    if cheque.status in DEAD_STATUSES:
        raise AppError(
            "A rejected/bounced/returned cheque cannot post cash.", code=error_codes.CHEQUE_NOT_CASHABLE
        )
    _require_same_currency(user=user, account_id=account_id, currency=cheque.currency)

    # receivable cheque → income; payable → expense
    txn_type = TransactionType.INCOME if cheque.direction == Cheque.Direction.RECEIVABLE else TransactionType.EXPENSE
    txn = txn_services.create_expense_income(
        user=user,
        txn_type=txn_type,
        amount=cheque.amount,
        account_id=account_id,
        category_id=category_id,
        party_id=cheque.counterparty_id,
        title=title or f"Cheque {cheque.cheque_number or cheque.id}",
        note=cheque.note,
        occurred_on=occurred_on or cheque.due_date,
        source_type="cheque",
        source_id=cheque.id,
    )
    cheque.linked_transaction = txn
    # Poolaki: status is a separate «تغییر وضعیت» control; link-cash only posts P&L.
    cheque.save(update_fields=["linked_transaction", "updated_at"])
    log_event(
        audit_constants.DUES_CHEQUE_CASH_LINKED,
        user=user,
        metadata={"cheque_id": cheque.id, "transaction_id": txn.id},
    )
    return cheque


@transaction.atomic
def unlink_cheque_cash(*, user, cheque_id: int) -> Cheque:
    """Reverse the cash posted for a cheque (e.g. it bounced after being recorded as received)."""
    cheque = _lock_cheque(user=user, cheque_id=cheque_id)
    if not cheque.linked_transaction_id:
        raise ConflictError(detail="Cheque has no linked cash transaction.", code=error_codes.CHEQUE_NOT_LINKED)
    txn_id = cheque.linked_transaction_id
    txn_services.delete_transaction(user=user, txn_id=txn_id)
    cheque.refresh_from_db()
    log_event(
        audit_constants.DUES_CHEQUE_CASH_UNLINKED,
        user=user,
        metadata={"cheque_id": cheque.id, "transaction_id": txn_id},
    )
    return cheque


@transaction.atomic
def link_debt_to_cash(
    *,
    user,
    debt_id: int,
    account_id: int,
    category_id: int | None = None,
    title: str = "",
    occurred_on: date | None = None,
) -> DebtParty:
    """Legacy (API rejects it in favour of the party ledger); kept for data migrations."""
    debt = DebtParty.objects.select_for_update().filter(id=debt_id, user=user).first()
    if debt is None:
        raise ResourceNotFoundError(detail="Debt not found.", code=error_codes.DEBT_NOT_FOUND)
    if debt.linked_transaction_id:
        raise ConflictError(detail="Debt already has a linked cash transaction.", code=error_codes.CONFLICT)
    _require_same_currency(user=user, account_id=account_id, currency=debt.currency)

    # they_owe settled by receiving money → income; i_owe → expense
    txn_type = TransactionType.INCOME if debt.direction == DebtParty.Direction.THEY_OWE else TransactionType.EXPENSE
    txn = txn_services.create_expense_income(
        user=user,
        txn_type=txn_type,
        amount=debt.amount,
        account_id=account_id,
        category_id=category_id,
        party_id=debt.party_id,
        title=title or debt.person_name or "Debt settlement",
        note=debt.note,
        occurred_on=occurred_on or debt.due_date or timezone.localdate(),
        source_type="debt",
        source_id=debt.id,
    )
    debt.linked_transaction = txn
    debt.status = DebtParty.Status.SETTLED
    debt.save(update_fields=["linked_transaction", "status", "updated_at"])
    return debt


@transaction.atomic
def mark_installment_paid(*, user, plan_id: int) -> InstallmentPlan:
    """Poolaki «پرداخت کردم» — advance paid_count without posting cash / P&L."""
    plan = _lock_plan(user=user, plan_id=plan_id)
    if plan.paid_count >= plan.count:
        raise ConflictError(detail="Installment plan is already fully paid.", code=error_codes.INSTALLMENT_FULLY_PAID)
    plan.paid_count += 1
    plan.save(update_fields=["paid_count", "updated_at"])
    log_event(
        audit_constants.DUES_INSTALLMENT_MARKED_PAID,
        user=user,
        metadata={"plan_id": plan.id, "paid_count": plan.paid_count},
    )
    return plan


@transaction.atomic
def unmark_installment_paid(*, user, plan_id: int) -> InstallmentPlan:
    """Undo the latest «پرداخت کردم». Linked cash (if any) stays — delete it from the ledger separately."""
    plan = _lock_plan(user=user, plan_id=plan_id)
    if plan.paid_count <= 0:
        raise ConflictError(detail="No paid installment to undo.", code=error_codes.INSTALLMENT_NOTHING_PAID)
    plan.paid_count -= 1
    plan.save(update_fields=["paid_count", "updated_at"])
    log_event(
        audit_constants.DUES_INSTALLMENT_UNMARKED,
        user=user,
        metadata={"plan_id": plan.id, "paid_count": plan.paid_count},
    )
    return plan


@transaction.atomic
def pay_installment_with_cash(
    *,
    user,
    plan_id: int,
    account_id: int,
    category_id: int | None = None,
    title: str = "",
    occurred_on: date | None = None,
) -> tuple[InstallmentPlan, object]:
    """Poolaki «افزودن تراکنش مرتبط» — mark next step paid AND post expense/income (P&L)."""
    plan = _lock_plan(user=user, plan_id=plan_id)
    if plan.paid_count >= plan.count:
        raise ConflictError(detail="Installment plan is already fully paid.", code=error_codes.INSTALLMENT_FULLY_PAID)
    _require_same_currency(user=user, account_id=account_id, currency=plan.currency)

    txn_type = TransactionType.EXPENSE if plan.direction == InstallmentPlan.Direction.PAYABLE else TransactionType.INCOME
    step = plan.paid_count + 1
    txn = txn_services.create_expense_income(
        user=user,
        txn_type=txn_type,
        amount=plan.installment_amount,
        account_id=account_id,
        category_id=category_id,
        party_id=plan.party_id,
        title=title or f"{plan.title} ({step}/{plan.count})",
        note=plan.note,
        occurred_on=occurred_on or timezone.localdate(),
        source_type="installment",
        source_id=plan.id,
    )
    plan.paid_count = step
    plan.save(update_fields=["paid_count", "updated_at"])
    log_event(
        audit_constants.DUES_INSTALLMENT_CASH_PAID,
        user=user,
        metadata={"plan_id": plan.id, "transaction_id": txn.id, "step": step},
    )
    return plan, txn
