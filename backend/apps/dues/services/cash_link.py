"""
Deep module: optionally attach a cash ledger transaction to an obligation/document.

Invariant: obligations never mutate AccountBook.balance by themselves.
Only this module (via ledger.services.transactions) creates the cash effect.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db import transaction

from apps.dues.models import Cheque, DebtParty, InstallmentPlan
from apps.ledger.models import TransactionType
from apps.ledger.services import transactions as txn_services
from apps.utils.exceptions import AppError, ResourceNotFoundError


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
    try:
        cheque = Cheque.objects.select_for_update().get(id=cheque_id, user=user)
    except Cheque.DoesNotExist as exc:
        raise ResourceNotFoundError(detail="Cheque not found.") from exc
    if cheque.linked_transaction_id:
        raise AppError("Cheque already has a linked cash transaction.")

    # receivable cheque → income; payable → expense
    txn_type = (
        TransactionType.INCOME if cheque.direction == Cheque.Direction.RECEIVABLE else TransactionType.EXPENSE
    )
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
    )
    txn.source_type = "cheque"
    txn.source_id = cheque.id
    txn.save(update_fields=["source_type", "source_id", "updated_at"])
    cheque.linked_transaction = txn
    # Poolaki: status is a separate «تغییر وضعیت» control; link-cash dialog only
    # posts optional P&L and must not mutate status (watch.log + status sheet).
    cheque.save(update_fields=["linked_transaction", "updated_at"])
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
    try:
        debt = DebtParty.objects.select_for_update().get(id=debt_id, user=user)
    except DebtParty.DoesNotExist as exc:
        raise ResourceNotFoundError(detail="Debt not found.") from exc
    if debt.linked_transaction_id:
        raise AppError("Debt already has a linked cash transaction.")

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
        occurred_on=occurred_on or debt.due_date or date.today(),
    )
    txn.source_type = "debt"
    txn.source_id = debt.id
    txn.save(update_fields=["source_type", "source_id", "updated_at"])
    debt.linked_transaction = txn
    debt.status = DebtParty.Status.SETTLED
    debt.save(update_fields=["linked_transaction", "status", "updated_at"])
    return debt


@transaction.atomic
def mark_installment_paid(*, user, plan_id: int) -> InstallmentPlan:
    """
    Poolaki «پرداخت کردم» — advance paid_count without posting cash / P&L.
    """
    try:
        plan = InstallmentPlan.objects.select_for_update().get(id=plan_id, user=user)
    except InstallmentPlan.DoesNotExist as exc:
        raise ResourceNotFoundError(detail="Installment plan not found.") from exc
    if plan.paid_count >= plan.count:
        raise AppError("Installment plan is already fully paid.")
    plan.paid_count += 1
    plan.save(update_fields=["paid_count", "updated_at"])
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
    """
    Poolaki «افزودن تراکنش مرتبط» — mark next step paid AND post expense/income (P&L).
    """
    try:
        plan = InstallmentPlan.objects.select_for_update().get(id=plan_id, user=user)
    except InstallmentPlan.DoesNotExist as exc:
        raise ResourceNotFoundError(detail="Installment plan not found.") from exc
    if plan.paid_count >= plan.count:
        raise AppError("Installment plan is already fully paid.")

    txn_type = (
        TransactionType.EXPENSE
        if plan.direction == InstallmentPlan.Direction.PAYABLE
        else TransactionType.INCOME
    )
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
        occurred_on=occurred_on or date.today(),
    )
    txn.source_type = "installment"
    txn.source_id = plan.id
    txn.save(update_fields=["source_type", "source_id", "updated_at"])
    plan.paid_count = step
    plan.save(update_fields=["paid_count", "updated_at"])
    return plan, txn
