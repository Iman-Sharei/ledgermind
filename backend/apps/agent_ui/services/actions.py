"""
Agent action registry — the ONLY way an agent suggestion can change user data.

Read freely, write with confirmation:
- the agent may stage any registered action — record a transaction, pay an installment, record a
  cheque's cash, categorise a transaction, set a budget… — but only the user's confirm applies it;
- at proposal time `validate_proposal` rejects anything unknown, malformed or pointing at objects
  the user does not own. The LLM gets those errors back (``propose_action`` tool) and can correct
  itself; `normalize_actions` drops them for deterministic producers. Hallucinated ids never reach
  the UI;
- at confirm time `apply_action` re-validates (payload may be edited by the user) and calls the
  regular domain services, so every ledger/dues invariant still applies.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from collections.abc import Callable

from django.utils import timezone
from rest_framework import serializers

from apps.agent_ui.services.guardrails import strip_pii
from apps.agent_ui.services.i18n import t
from apps.budget.models import BudgetLimit
from apps.dues.models import Cheque, InstallmentPlan
from apps.ledger.models import AccountBook, Category, Currency, Transaction, TransactionType
from apps.utils import error_codes
from apps.utils.exceptions import BusinessRuleViolationError

logger = logging.getLogger(__name__)

MONEY = {"max_digits": 18, "decimal_places": 2, "min_value": Decimal("0.01")}
MAX_ACTIONS = 6
AGENT_SOURCE = "agent"  # Transaction.source_type of cash the agent recorded (after the user confirmed)


# ---------------------------------------------------------------- payload schemas


class CreateReminderPayload(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    note = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")
    due_at = serializers.DateTimeField(required=False)
    due_in_days = serializers.IntegerField(min_value=0, max_value=365, required=False, default=3)


class UpsertBudgetPayload(serializers.Serializer):
    category_id = serializers.IntegerField(min_value=1)
    limit_amount = serializers.DecimalField(**MONEY)
    currency = serializers.ChoiceField(choices=Currency.choices)
    year = serializers.IntegerField(min_value=2000, max_value=2100, required=False)
    month = serializers.IntegerField(min_value=1, max_value=12, required=False)
    account_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)


class ShiftBudgetPayload(serializers.Serializer):
    from_budget_id = serializers.IntegerField(min_value=1)
    to_budget_id = serializers.IntegerField(min_value=1)
    amount = serializers.DecimalField(**MONEY)


class FileUnderSubcategoryPayload(serializers.Serializer):
    parent_id = serializers.IntegerField(min_value=1)
    name = serializers.CharField(max_length=120)
    transaction_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), min_length=1, max_length=200)


class CreateTransactionPayload(serializers.Serializer):
    type = serializers.ChoiceField(choices=[TransactionType.EXPENSE, TransactionType.INCOME])
    amount = serializers.DecimalField(**MONEY)
    account_id = serializers.IntegerField(min_value=1)
    occurred_on = serializers.DateField(required=False)
    category_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    title = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    note = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")


class CreateTransferPayload(serializers.Serializer):
    from_account_id = serializers.IntegerField(min_value=1)
    to_account_id = serializers.IntegerField(min_value=1)
    amount = serializers.DecimalField(**MONEY)
    fx_rate = serializers.DecimalField(max_digits=24, decimal_places=10, min_value=Decimal("0.0000000001"), required=False)
    to_amount = serializers.DecimalField(**MONEY, required=False)
    occurred_on = serializers.DateField(required=False)
    title = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class SetTransactionCategoryPayload(serializers.Serializer):
    transaction_id = serializers.IntegerField(min_value=1)
    category_id = serializers.IntegerField(min_value=1)


class ChequeStatusPayload(serializers.Serializer):
    cheque_id = serializers.IntegerField(min_value=1)
    status = serializers.ChoiceField(choices=Cheque.Status.choices)


class ChequeCashPayload(serializers.Serializer):
    cheque_id = serializers.IntegerField(min_value=1)
    account_id = serializers.IntegerField(min_value=1)
    category_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)


class InstallmentCashPayload(serializers.Serializer):
    plan_id = serializers.IntegerField(min_value=1)
    account_id = serializers.IntegerField(min_value=1)
    category_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)


class InstallmentPayload(serializers.Serializer):
    plan_id = serializers.IntegerField(min_value=1)


class CategoryDrillPayload(serializers.Serializer):
    category_id = serializers.IntegerField(min_value=1)
    year = serializers.IntegerField(min_value=2000, max_value=2100, required=False)
    month = serializers.IntegerField(min_value=1, max_value=12, required=False)


class SuggestLinkCashPayload(serializers.Serializer):
    """Navigation only: open the cheque / installment so the user picks the account themselves."""

    cheque_id = serializers.IntegerField(min_value=1, required=False)
    plan_id = serializers.IntegerField(min_value=1, required=False)

    def validate(self, attrs):
        if not attrs.get("cheque_id") and not attrs.get("plan_id"):
            raise serializers.ValidationError("cheque_id or plan_id is required.")
        return attrs


# ---------------------------------------------------------------- ownership prechecks

_REF_MODELS = (
    ("category_id", Category),
    ("parent_id", Category),
    ("from_budget_id", BudgetLimit),
    ("to_budget_id", BudgetLimit),
    ("account_id", AccountBook),
    ("from_account_id", AccountBook),
    ("to_account_id", AccountBook),
    ("transaction_id", Transaction),
    ("cheque_id", Cheque),
    ("plan_id", InstallmentPlan),
)
_REF_LIST_MODELS = (("transaction_ids", Transaction),)


def owned_ids(user, payloads) -> dict:
    """{model: ids of that model the user owns} for every id the payloads reference — one query per model."""
    wanted: dict = {}
    for payload in payloads:
        for field, model in _REF_MODELS:
            if payload.get(field) is not None:
                wanted.setdefault(model, set()).add(payload[field])
        for field, model in _REF_LIST_MODELS:
            wanted.setdefault(model, set()).update(payload.get(field) or [])
    return {model: set(model.objects.filter(user=user, id__in=ids).values_list("id", flat=True)) for model, ids in wanted.items() if ids}


def _foreign_refs(user, payload: dict, owned: dict | None = None) -> list[tuple[str, int]]:
    """Referenced ids that do not exist for this user (IDOR guard at proposal time)."""
    owned = owned_ids(user, [payload]) if owned is None else owned
    foreign = [(field, payload[field]) for field, model in _REF_MODELS if payload.get(field) is not None and payload[field] not in owned.get(model, ())]
    for field, model in _REF_LIST_MODELS:
        foreign += [(field, pk) for pk in payload.get(field) or [] if pk not in owned.get(model, ())]
    return foreign


# ---------------------------------------------------------------- appliers


def _apply_create_reminder(user, p: dict) -> dict:
    from apps.dues.services import reminders as reminder_services

    due_at = p.get("due_at") or timezone.now() + timedelta(days=p.get("due_in_days", 3))
    reminder = reminder_services.create_reminder(
        user=user, title=p["title"], due_at=due_at, note=p.get("note", ""), source_type=AGENT_SOURCE
    )
    return {"reminder_id": reminder.id}


def _apply_upsert_budget(user, p: dict) -> dict:
    from apps.budget.services import budget as budget_services

    from apps.budget.models import BudgetLimit

    today = timezone.localdate()
    year, month = p.get("year") or today.year, p.get("month") or today.month
    before = BudgetLimit.objects.filter(
        user=user, category_id=p["category_id"], account_id=p.get("account_id"), year=year, month=month
    ).values_list("limit_amount", flat=True).first()
    obj = budget_services.upsert_budget(
        user=user,
        category_id=p["category_id"],
        year=year,
        month=month,
        limit_amount=p["limit_amount"],
        currency=p["currency"],
        account_id=p.get("account_id"),
    )
    # previous_limit (None = the budget was created) lets undo restore or remove it
    return {"budget_id": obj.id, "limit": str(obj.limit_amount), "previous_limit": str(before) if before is not None else None}


def _apply_shift_budget(user, p: dict) -> dict:
    from apps.budget.services import budget as budget_services

    source, target = budget_services.shift_budget_limit(
        user=user, from_budget_id=p["from_budget_id"], to_budget_id=p["to_budget_id"], amount=p["amount"]
    )
    return {
        "from_budget_id": source.id,
        "from_limit": str(source.limit_amount),
        "to_budget_id": target.id,
        "to_limit": str(target.limit_amount),
        "amount": str(p["amount"]),
    }


def _apply_file_under_subcategory(user, p: dict) -> dict:
    from apps.ledger.services import categories as category_services

    child, moved = category_services.file_under_subcategory(
        user=user, parent_id=p["parent_id"], name=p["name"], transaction_ids=p["transaction_ids"]
    )
    return {"category_id": child.id, "moved": moved}


def _apply_create_transaction(user, p: dict) -> dict:
    from apps.ledger.services import transactions as txn_services

    txn = txn_services.create_expense_income(
        user=user,
        txn_type=p["type"],
        amount=p["amount"],
        account_id=p["account_id"],
        occurred_on=p.get("occurred_on") or timezone.localdate(),
        category_id=p.get("category_id"),
        title=p.get("title", ""),
        note=p.get("note", ""),
        source_type=AGENT_SOURCE,
    )
    return {"transaction_id": txn.id}


def _apply_create_transfer(user, p: dict) -> dict:
    from apps.ledger.services import transactions as txn_services

    txn = txn_services.create_transfer(
        user=user,
        amount=p["amount"],
        from_account_id=p["from_account_id"],
        to_account_id=p["to_account_id"],
        occurred_on=p.get("occurred_on") or timezone.localdate(),
        title=p.get("title", ""),
        to_amount=p.get("to_amount"),
        fx_rate=p.get("fx_rate"),
    )
    return {"transaction_id": txn.id, "to_amount": str(txn.to_amount or txn.amount)}


def _apply_set_category(user, p: dict) -> dict:
    from apps.ledger.services import transactions as txn_services

    previous = txn_services.get_transaction(user=user, txn_id=p["transaction_id"]).category_id
    txn = txn_services.update_expense_income(user=user, txn_id=p["transaction_id"], category_id=p["category_id"])
    return {"transaction_id": txn.id, "category_id": txn.category_id, "previous_category_id": previous}


def _apply_cheque_status(user, p: dict) -> dict:
    from apps.dues.services import cheques as cheque_services

    previous = cheque_services.get_cheque(user=user, cheque_id=p["cheque_id"]).status
    cheque = cheque_services.update_cheque_status(user=user, cheque_id=p["cheque_id"], status=p["status"])
    return {"cheque_id": cheque.id, "status": cheque.status, "previous_status": previous}


def _apply_cheque_cash(user, p: dict) -> dict:
    from apps.dues.services import cash_link

    cheque = cash_link.link_cheque_to_cash(
        user=user, cheque_id=p["cheque_id"], account_id=p["account_id"], category_id=p.get("category_id")
    )
    return {"cheque_id": cheque.id, "transaction_id": cheque.linked_transaction_id}


def _apply_installment_cash(user, p: dict) -> dict:
    from apps.dues.services import cash_link

    plan, txn = cash_link.pay_installment_with_cash(
        user=user, plan_id=p["plan_id"], account_id=p["account_id"], category_id=p.get("category_id")
    )
    return {"plan_id": plan.id, "transaction_id": txn.id, "paid_count": plan.paid_count}


def _apply_installment_paid(user, p: dict) -> dict:
    from apps.dues.services import cash_link

    plan = cash_link.mark_installment_paid(user=user, plan_id=p["plan_id"])
    return {"plan_id": plan.id, "paid_count": plan.paid_count}


def _navigation(user, p: dict) -> dict:
    return {"applied": False, "payload": p}


@dataclass(frozen=True)
class ActionSpec:
    serializer: type[serializers.Serializer]
    apply: Callable[[object, dict], dict]
    help: str
    side_effect: bool = True


REGISTRY: dict[str, ActionSpec] = {
    "create_transaction": ActionSpec(
        CreateTransactionPayload, _apply_create_transaction, "record an expense or income the user described"
    ),
    "create_transfer": ActionSpec(
        CreateTransferPayload, _apply_create_transfer, "move money between two of the user's accounts (cross-currency: fx_rate or to_amount)"
    ),
    "set_transaction_category": ActionSpec(
        SetTransactionCategoryPayload, _apply_set_category, "put an existing expense/income into one of the user's categories"
    ),
    "pay_installment_cash": ActionSpec(
        InstallmentCashPayload, _apply_installment_cash, "pay the next installment of a plan from an account (records the cash)"
    ),
    "mark_installment_paid": ActionSpec(
        InstallmentPayload, _apply_installment_paid, "mark the next installment paid without recording cash"
    ),
    "link_cheque_cash": ActionSpec(ChequeCashPayload, _apply_cheque_cash, "record a cheque's money in an account"),
    "update_cheque_status": ActionSpec(ChequeStatusPayload, _apply_cheque_status, "change a cheque's status"),
    "upsert_budget_limit": ActionSpec(UpsertBudgetPayload, _apply_upsert_budget, "set a monthly limit for an expense category"),
    "shift_budget_limit": ActionSpec(
        ShiftBudgetPayload, _apply_shift_budget, "move unused limit from one budget to another of the same month and currency"
    ),
    "create_subcategory": ActionSpec(
        FileUnderSubcategoryPayload,
        _apply_file_under_subcategory,
        "create (or reuse) a subcategory of a top-level category and move the listed transactions from that parent into it",
    ),
    "create_reminder": ActionSpec(CreateReminderPayload, _apply_create_reminder, "remind the user later"),
    "open_category_drill": ActionSpec(
        CategoryDrillPayload, _navigation, "open a category's report (navigation only)", side_effect=False
    ),
    "suggest_link_cash": ActionSpec(
        SuggestLinkCashPayload, _navigation, "open a cheque / installment so the user records it (navigation only)", side_effect=False
    ),
}
ALLOWED_ACTION_TYPES = frozenset(REGISTRY)


def describe_actions() -> str:
    """One line per action type with its payload fields (`?` = optional) — fed to the LLM tool."""
    lines = []
    for name, spec in REGISTRY.items():
        fields = ", ".join(f"{f}{'' if field.required else '?'}" for f, field in spec.serializer().fields.items())
        lines.append(f"- {name}: {spec.help}. payload: {{{fields}}}")
    return "\n".join(lines)


def _validate_payload(action_type: str, payload) -> serializers.Serializer:
    spec = REGISTRY[action_type]
    ser = spec.serializer(data=payload if isinstance(payload, dict) else {})
    ser.is_valid(raise_exception=False)
    return ser


def _error_lines(errors: dict) -> list[str]:
    lines = []
    for field, msgs in errors.items():
        msg = msgs[0] if isinstance(msgs, list) and msgs else msgs
        lines.append(f"{field}: {msg}")
    return lines


LLM_ORIGIN = "llm"


def _own(user, model, pk):
    return model.objects.filter(user=user, id=pk).first() if pk else None


def _account(user, pk) -> tuple[str, str]:
    acc = _own(user, AccountBook, pk)
    return (acc.name, acc.currency) if acc else ("", "")


def _category(user, pk) -> str:
    cat = _own(user, Category, pk)
    return cat.name if cat else ""


def _shift_label(user, p: dict, locale: str) -> str:
    budget = BudgetLimit.objects.filter(user=user, id=p["from_budget_id"]).select_related("category").first()
    return t("action_shift_budget", locale, amount=p["amount"], currency=budget.currency if budget else "", name=budget.category.name if budget else "")


def _txn_category_label(user, p: dict, locale: str) -> str:
    txn = _own(user, Transaction, p["transaction_id"])
    return t("action_set_category", locale, title=txn.title if txn else "", name=_category(user, p["category_id"]))


# One template per registry action (a test keeps the two in step): (user, validated payload, locale) → button text.
_LABELS: dict[str, Callable[[object, dict, str], str]] = {
    "create_transaction": lambda u, p, lc: t(
        "action_record",
        lc,
        type=t(f"type_{p['type']}", lc),
        amount=p["amount"],
        currency=_account(u, p["account_id"])[1],
        account=_account(u, p["account_id"])[0],
    ),
    "create_transfer": lambda u, p, lc: t(
        "action_transfer",
        lc,
        amount=p["amount"],
        currency=_account(u, p["from_account_id"])[1],
        source=_account(u, p["from_account_id"])[0],
        target=_account(u, p["to_account_id"])[0],
    ),
    "set_transaction_category": _txn_category_label,
    "pay_installment_cash": lambda u, p, lc: t("action_pay_installment", lc, account=_account(u, p["account_id"])[0]),
    "mark_installment_paid": lambda u, p, lc: t("action_mark_paid", lc),
    "link_cheque_cash": lambda u, p, lc: t("action_link_cash", lc, account=_account(u, p["account_id"])[0]),
    "update_cheque_status": lambda u, p, lc: t("action_cheque_status", lc, status=Cheque.Status(p["status"]).label),
    "upsert_budget_limit": lambda u, p, lc: t(
        "action_set_budget", lc, limit=p["limit_amount"], currency=p["currency"], name=_category(u, p["category_id"])
    ),
    "shift_budget_limit": _shift_label,
    "create_subcategory": lambda u, p, lc: t(
        "action_create_subcategory", lc, count=len(p["transaction_ids"]), parent=_category(u, p["parent_id"]), name=p["name"]
    ),
    "create_reminder": lambda u, p, lc: t("action_reminder", lc, title=p["title"]),
    "open_category_drill": lambda u, p, lc: t("action_drill", lc, name=_category(u, p["category_id"])),
    "suggest_link_cash": lambda u, p, lc: t("action_open_to_record", lc),
}


def payload_label(user, action_type: str, payload: dict, locale: str) -> str:
    """Button text built from the validated payload, so what the user confirms is what gets applied."""
    return _LABELS[action_type](user, payload, locale)


def validate_proposal(user, raw, *, owned: dict | None = None, locale: str = "en") -> tuple[dict | None, list[str]]:
    """Validate one proposed action → (clean action, []) or (None, readable errors).

    `owned` (from `owned_ids`) lets a caller validating many actions check ownership in one query per model.
    An action the model proposed (`origin: llm`) never chooses its own button text: the label is rebuilt from
    the validated payload and the model's wording is kept only as a `hint` shown under the buttons.
    """
    if not isinstance(raw, dict) or raw.get("type") not in REGISTRY:
        kind = raw.get("type") if isinstance(raw, dict) else type(raw).__name__
        return None, [f"unknown action type {kind!r}; allowed: {', '.join(sorted(REGISTRY))}"]
    ser = _validate_payload(raw["type"], raw.get("payload"))
    if ser.errors:
        return None, _error_lines(ser.errors)
    foreign = _foreign_refs(user, ser.validated_data, owned)
    if foreign:
        return None, [f"{field} {pk} does not exist for this user" for field, pk in foreign]
    action = {
        "type": raw["type"],
        "label": strip_pii(str(raw.get("label") or raw["type"]))[:120],
        "payload": dict(ser.data),
        "side_effect": REGISTRY[raw["type"]].side_effect,
    }
    if raw.get("origin") == LLM_ORIGIN:
        hint = strip_pii(str(raw["hint"] if "hint" in raw else raw.get("label") or ""))[:120].strip()
        label = payload_label(user, raw["type"], ser.validated_data, locale)
        action.update(origin=LLM_ORIGIN, label=label, **({"hint": hint} if hint and hint != label else {}))
    return action, []


def proposal_owned_ids(user, raw_actions) -> dict:
    """`owned_ids` for a batch of raw proposals (invalid ones are skipped here and rejected later)."""
    payloads = []
    for raw in raw_actions if isinstance(raw_actions, list) else []:
        if isinstance(raw, dict) and raw.get("type") in REGISTRY:
            ser = _validate_payload(raw["type"], raw.get("payload"))
            if not ser.errors:
                payloads.append(ser.validated_data)
    return owned_ids(user, payloads)


def normalize_actions(user, raw_actions, *, max_actions: int = MAX_ACTIONS, owned: dict | None = None, locale: str = "en") -> list[dict]:
    """Proposal-time filter for deterministic producers: invalid entries are dropped (and logged)."""
    clean: list[dict] = []
    if not isinstance(raw_actions, list):
        return clean
    owned = proposal_owned_ids(user, raw_actions) if owned is None else owned
    seen: set[str] = set()
    for raw in raw_actions:
        if len(clean) >= max_actions:
            break
        action, errors = validate_proposal(user, raw, owned=owned, locale=locale)
        if errors:
            logger.info("Dropping agent action %r: %s", raw.get("type") if isinstance(raw, dict) else raw, errors)
            continue
        key = f"{action['type']}:{sorted(action['payload'].items())}"
        if key in seen:  # the LLM and a deterministic node may stage the same thing
            continue
        seen.add(key)
        clean.append(action)
    return clean


def apply_action(user, action: dict, overrides: dict | None = None) -> dict:
    action_type = action.get("type")
    if action_type not in REGISTRY:
        raise BusinessRuleViolationError(detail=f"Unsupported action type: {action_type}", code=error_codes.AGENT_INVALID_ACTION)
    payload = {**(action.get("payload") or {}), **(overrides or {})}
    ser = _validate_payload(action_type, payload)
    if ser.errors:
        raise BusinessRuleViolationError(
            detail=f"Invalid {action_type} payload: {ser.errors}", code=error_codes.AGENT_INVALID_ACTION
        )
    result = REGISTRY[action_type].apply(user, dict(ser.validated_data))
    return {"type": action_type, "applied": REGISTRY[action_type].side_effect, **result}
