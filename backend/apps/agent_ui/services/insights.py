"""
Proactive insights — deterministic detectors over fresh ledger/dues data.

Each detector returns plain dicts; `refresh_insights` persists them as AgentSuggestion(kind=insight),
deduplicated by `insight_key`, snoozed after a dismiss, and expired once the condition clears.
Every proposed write is a registry action the user must confirm. Covers the home-strip touchpoints of
docs/POOLAKI-4.3.0-REVERSE-ENGINEERING.md §10: budget at risk (+ a new limit), uncategorised transactions,
cash shortfall with payment priority, due cheques / installments (pay from a funded account, or open it
when no account can cover it), spending spikes and a first budget plan — plus moving spare limit from an
under-used budget to an over-pressed one, and giving a frequent merchant its own subcategory.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import date, timedelta
from decimal import ROUND_CEILING, Decimal

from actlog import log_event
from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.utils import timezone

from apps.agent_ui.models import AgentSuggestion
from apps.agent_ui.services.actions import normalize_actions, proposal_owned_ids
from apps.agent_ui.services.budget_planner import nice_round_down, nice_round_up, propose_budget_plan
from apps.agent_ui.services.categorizer import suggest_categories
from apps.agent_ui.services.hydrate import hydrate_context
from apps.agent_ui.services.i18n import resolve_locale, t
from apps.agent_ui.services import learning
from apps.agent_ui.services.memory import normalize_text
from apps.dues.models import Cheque, InstallmentPlan
from apps.ledger.models import AccountBook, Transaction, TransactionType
from apps.ledger.services.transactions import TRANSFER_FEE
from apps.utils import audit_constants

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
SPIKE_RATIO = Decimal("1.5")
INSTALLMENT_LEAD_DAYS = 3
UNCATEGORIZED_DAYS = 30
UNCATEGORIZED_CONFIDENCE = 0.6
MERCHANT_DAYS = 90
MERCHANT_MIN_COUNT = 3
MERCHANT_MAX_INSIGHTS = 2
MERCHANT_MAX_MOVE = 200


def _open_accounts(user) -> list[AccountBook]:
    return list(AccountBook.objects.filter(user=user, is_archived=False).order_by("-balance", "id"))


def _best_account(*, accounts: list[AccountBook], currency: str, amount: Decimal | None, outbound: bool) -> AccountBook | None:
    """`accounts` = `_open_accounts(user)`, loaded once per detection run (not once per insight)."""
    for account in (a for a in accounts if a.currency == currency):
        if not outbound or amount is None or not account.track_balance or account.balance >= amount:
            return account
    return None


def _raise_limit_action(b: dict, locale: str) -> dict | None:
    """Budget near / over its limit → propose the month-end projection as the new limit (user decides)."""
    new_limit = nice_round_up(Decimal(b["projected_spent"]), b["currency"])
    if new_limit <= Decimal(b["limit_amount"]):
        return None
    return {
        "type": "upsert_budget_limit",
        "label": t("action_raise_budget", locale, limit=new_limit, currency=b["currency"]),
        "payload": {
            "category_id": b["category_id"],
            "limit_amount": str(new_limit),
            "currency": b["currency"],
            "year": b["year"],
            "month": b["month"],
            "account_id": b.get("account_id"),
        },
    }


def _shift_limit_action(b: dict, budgets: list[dict], locale: str) -> dict | None:
    """Alternative to raising a limit: move spare limit from the month's most under-used budget (same currency).

    Spare = limit minus the donor's own month-end projection, capped at half its limit so one budget is never
    emptied for another; the service re-checks the donor's unused limit when the user confirms.
    """
    need = max(Decimal(b["projected_spent"]), Decimal(b["spent"])) - Decimal(b["limit_amount"])
    if need <= 0:
        return None
    donor, spare = None, Decimal("0")
    for d in budgets:
        if d["id"] == b["id"] or d["over_limit"] or d["projected_over_limit"]:
            continue
        if (d["year"], d["month"], d["currency"]) != (b["year"], b["month"], b["currency"]):
            continue
        limit = Decimal(d["limit_amount"])
        free = min(limit - max(Decimal(d["projected_spent"]), Decimal(d["spent"])), limit / 2)
        if free > spare:
            donor, spare = d, free
    if donor is None:
        return None
    amount = min(nice_round_up(need, b["currency"]), nice_round_down(spare, b["currency"]))
    if amount <= 0:
        return None
    return {
        "type": "shift_budget_limit",
        "label": t("action_shift_budget", locale, amount=amount, currency=b["currency"], name=donor["category_name"]),
        "payload": {"from_budget_id": donor["id"], "to_budget_id": b["id"], "amount": str(amount)},
    }


def _budget_insights(h: dict, locale: str) -> list[dict]:
    out = []
    for b in h["budgets"]:
        numbers = {k: b[k] for k in ("limit_amount", "spent", "projected_spent", "currency", "progress")}
        drill = {
            "type": "open_category_drill",
            "label": t("action_drill", locale, name=b["category_name"]),
            "payload": {"category_id": b["category_id"], "year": b["year"], "month": b["month"]},
        }
        actions = [drill, *filter(None, [_raise_limit_action(b, locale), _shift_limit_action(b, h["budgets"], locale)])]
        if b["over_limit"]:
            out.append(
                {
                    "key": f"budget_over:{b['id']}:{b['year']}-{b['month']:02d}",
                    "kind": "budget_over",
                    "severity": "high",
                    "exclusive": True,  # raise the limit OR move spare limit, never both
                    "summary": t("insight_budget_over", locale, name=b["category_name"], spent=b["spent"], limit=b["limit_amount"], currency=b["currency"]),
                    "numbers": numbers,
                    "actions": actions,
                }
            )
        elif b["projected_over_limit"] and h["day_of_month"] >= 5:
            out.append(
                {
                    "key": f"budget_pace:{b['id']}:{b['year']}-{b['month']:02d}",
                    "kind": "budget_pace",
                    "severity": "medium",
                    "exclusive": True,
                    "summary": t("insight_budget_pace", locale, name=b["category_name"], projected=b["projected_spent"], limit=b["limit_amount"], currency=b["currency"]),
                    "numbers": numbers,
                    "actions": actions,
                }
            )
    return out


def _fx_cover_action(*, user, h: dict, currency: str, gap: Decimal, locale: str) -> dict | None:
    """FX tip: cover a shortfall in one currency with spare cash held in another, at a stored rate."""
    from apps.ledger.services import fx

    target = (
        AccountBook.objects.filter(user=user, is_archived=False, track_balance=True, currency=currency).order_by("-balance", "id").first()
    )
    if target is None:
        return None
    for other, balance in h["balances_by_currency"].items():
        rate = fx.get_rate(other, currency) if other != currency else None
        if rate is None:
            continue
        spare = Decimal(balance) - Decimal((h["obligations_30d"].get(other) or {}).get("payable", "0"))
        needed = (gap / rate.rate).quantize(Decimal("0.01"), rounding=ROUND_CEILING)
        source = (
            AccountBook.objects.filter(user=user, is_archived=False, track_balance=True, currency=other, balance__gte=needed)
            .order_by("-balance", "id")
            .first()
        )
        if needed > spare or source is None:
            continue
        return {
            "type": "create_transfer",
            "label": t("action_fx_cover", locale, amount=needed, currency=other, target=currency),
            "payload": {
                "from_account_id": source.id,
                "to_account_id": target.id,
                "amount": str(needed),
                "fx_rate": str(rate.rate),
                "title": t("fx_cover_title", locale, currency=currency),
            },
        }
    return None


def _cash_insights(*, user, h: dict, locale: str) -> list[dict]:
    out = []
    for ccy, ob in h["obligations_30d"].items():
        due = Decimal(ob["payable"])
        cash = Decimal(h["balances_by_currency"].get(ccy, "0"))
        if due > 0 and due > cash:
            # Payment prioritisation: earliest due first, covered while cash lasts.
            remaining, priority = cash, []
            for item in (p for p in h.get("payables_30d", []) if p["currency"] == ccy):
                amount = Decimal(item["amount"])
                covered = remaining >= amount
                remaining -= amount if covered else Decimal("0")
                priority.append({**item, "covered": covered})
            lines = [
                t(
                    "priority_line",
                    locale,
                    n=i + 1,
                    label=p["label"],
                    amount=p["amount"],
                    currency=ccy,
                    due=p["due_date"],
                    status=t("priority_covered" if p["covered"] else "priority_uncovered", locale),
                )
                for i, p in enumerate(priority[:5])
            ]
            out.append(
                {
                    "key": f"cash_shortfall:{ccy}:{h['as_of'][:7]}",
                    "kind": "cash_shortfall",
                    "severity": "high",
                    "summary": t("insight_cash_shortfall", locale, due=str(due), cash=str(cash), currency=ccy),
                    "rationale": "\n".join(lines),
                    "numbers": {"currency": ccy, "payable_30d": str(due), "cash": str(cash), "gap": str(due - cash), "priority": priority[:10]},
                    "actions": [
                        {
                            "type": "create_reminder",
                            "label": t("action_cash_reminder", locale),
                            "payload": {
                                "title": t("action_cash_reminder", locale),
                                "note": t("insight_cash_shortfall", locale, due=str(due), cash=str(cash), currency=ccy),
                                "due_in_days": 1,
                            },
                        },
                        *filter(None, [_fx_cover_action(user=user, h=h, currency=ccy, gap=due - cash, locale=locale)]),
                    ],
                }
            )
    return out


def _cheque_insights(*, user, h: dict, locale: str) -> list[dict]:
    out = []
    accounts = _open_accounts(user) if h["overdue_cheques"] else []
    for c in h["overdue_cheques"]:
        actions = [
            {
                "type": "update_cheque_status",
                "label": t("action_mark_cleared", locale),
                "payload": {"cheque_id": c["id"], "status": Cheque.Status.CLEARED},
            }
        ]
        if not c["linked"]:
            account = _best_account(
                accounts=accounts, currency=c["currency"], amount=Decimal(c["amount"]), outbound=c["direction"] == Cheque.Direction.PAYABLE
            )
            actions.append(
                {"type": "link_cheque_cash", "label": t("action_link_cash", locale, account=account.name), "payload": {"cheque_id": c["id"], "account_id": account.id}}
                if account is not None
                else {"type": "suggest_link_cash", "label": t("action_open_to_record", locale), "payload": {"cheque_id": c["id"]}}
            )
        out.append(
            {
                "key": f"cheque_overdue:{c['id']}:{c['due_date']}",
                "kind": "cheque_overdue",
                "severity": "medium",
                "summary": t("insight_cheque_overdue", locale, label=c["party"] or c["id"], amount=c["amount"], currency=c["currency"]),
                "numbers": c,
                "actions": actions,
            }
        )
    return out


def _installment_insights(*, user, h: dict, locale: str) -> list[dict]:
    out = []
    today = date.fromisoformat(h["as_of"])
    horizon = today + timedelta(days=INSTALLMENT_LEAD_DAYS)
    accounts = _open_accounts(user) if h["open_installments"] else []
    for p in h["open_installments"]:
        if not p["next_due_date"]:
            continue
        due = date.fromisoformat(p["next_due_date"])
        if due > horizon:
            continue
        outbound = p["direction"] == InstallmentPlan.Direction.PAYABLE
        account = _best_account(accounts=accounts, currency=p["currency"], amount=Decimal(p["installment_amount"]), outbound=outbound)
        actions = [
            {"type": "pay_installment_cash", "label": t("action_pay_installment", locale, account=account.name), "payload": {"plan_id": p["id"], "account_id": account.id}}
            if account is not None
            else {"type": "suggest_link_cash", "label": t("action_open_to_record", locale), "payload": {"plan_id": p["id"]}},
            {"type": "mark_installment_paid", "label": t("action_mark_paid", locale), "payload": {"plan_id": p["id"]}},
        ]
        out.append(
            {
                "key": f"installment_due:{p['id']}:step:{p['paid_count'] + 1}",
                "kind": "installment_due",
                "severity": "high" if due < today else "medium",
                "exclusive": True,  # pay it OR mark it paid: both would also mark the next installment
                "summary": t("insight_installment_due", locale, title=p["title"], amount=p["installment_amount"], currency=p["currency"], due=p["next_due_date"]),
                "numbers": p,
                "actions": actions,
            }
        )
    return out


def _spike_insights(h: dict, locale: str) -> list[dict]:
    full = [m for m in h["months"] if not m["partial"]]
    current = next((m for m in h["months"] if m["partial"]), None)
    if not full or current is None or h["day_of_month"] < 7:
        return []
    baseline: dict[int, Decimal] = {}
    for m in full:
        for row in m["breakdown"]:
            if row["category_id"] is not None:
                baseline[row["category_id"]] = baseline.get(row["category_id"], Decimal("0")) + Decimal(row["amount"])
    avg_expense = sum((Decimal(m["expense_total"]) for m in full), Decimal("0")) / len(full)
    out = []
    for row in current["breakdown"]:
        cid = row["category_id"]
        if cid is None or cid not in baseline:
            continue
        usual = baseline[cid] / len(full)
        amount = Decimal(row["amount"])
        if usual > 0 and amount >= usual * SPIKE_RATIO and amount >= avg_expense * Decimal("0.1"):
            ratio = (amount / usual).quantize(Decimal("0.1"))
            out.append(
                {
                    "key": f"spending_spike:{cid}:{h['as_of'][:7]}",
                    "kind": "spending_spike",
                    "severity": "low",
                    "summary": t("insight_spending_spike", locale, name=row["name"], amount=row["amount"], currency=h["primary_currency"], ratio=ratio),
                    "numbers": {"category_id": cid, "amount": row["amount"], "usual": str(usual.quantize(Decimal("0.01"))), "ratio": str(ratio)},
                    "actions": [
                        {
                            "type": "open_category_drill",
                            "label": t("action_drill", locale, name=row["name"]),
                            "payload": {"category_id": cid, "year": current["year"], "month": current["month"]},
                        }
                    ],
                }
            )
    return out


def _uncategorized_insights(*, user, h: dict, locale: str) -> list[dict]:
    """Recent expenses / income without a category → up to 3 confident category proposals."""
    since = date.fromisoformat(h["as_of"]) - timedelta(days=UNCATEGORIZED_DAYS)
    qs = Transaction.objects.filter(
        user=user, category__isnull=True, type__in=(TransactionType.EXPENSE, TransactionType.INCOME), occurred_on__gte=since
    )
    rows = list(qs.order_by("-occurred_on", "-id")[:20])
    if not rows:
        return []
    actions = []
    for txn in rows:
        if len(actions) == 3:
            break
        best = suggest_categories(user=user, title=txn.title, txn_type=txn.type, limit=1) if txn.title else []
        if best and best[0]["confidence"] >= UNCATEGORIZED_CONFIDENCE:
            actions.append(
                {
                    "type": "set_transaction_category",
                    "label": t("action_set_category", locale, title=txn.title[:40], name=best[0]["name"]),
                    "payload": {"transaction_id": txn.id, "category_id": best[0]["category_id"]},
                }
            )
    count = qs.count()
    return [
        {
            "key": f"uncategorized:{h['as_of'][:7]}",
            "kind": "uncategorized",
            "severity": "low",
            "summary": t("insight_uncategorized", locale, count=count),
            "numbers": {"count": count, "transaction_ids": [r.id for r in rows[:10]]},
            "actions": actions,
        }
    ]


def _merchant_key(title: str) -> str:
    return " ".join(normalize_text(title).split())


def _merchant_subcategory_insights(*, user, h: dict, locale: str) -> list[dict]:
    """A merchant recorded 3+ times straight under a top-level expense category → file it under a subcategory.

    Reuses a matching existing child when the categorizer is confident (e.g. "Yandex Go" → Transport › Taxi),
    otherwise proposes a new subcategory named after the merchant. Confirm-to-apply like everything else.
    """
    since = date.fromisoformat(h["as_of"]) - timedelta(days=MERCHANT_DAYS)
    rows = (
        Transaction.objects.filter(
            user=user,
            type=TransactionType.EXPENSE,
            category__isnull=False,
            category__parent__isnull=True,
            occurred_on__gte=since,
        )
        .exclude(title="")
        .exclude(source_type=TRANSFER_FEE)
        .order_by("-occurred_on", "-id")
        .values_list("id", "title", "category_id", "category__name")[:2000]
    )
    groups: dict[tuple[int, str], dict] = {}
    for txn_id, title, category_id, parent_name in rows:
        key = _merchant_key(title)
        if not key or key == _merchant_key(parent_name):
            continue  # "Rent" under "Rent" needs no subcategory
        group = groups.setdefault((category_id, key), {"ids": [], "titles": Counter(), "parent": parent_name})
        group["ids"].append(txn_id)
        group["titles"][title.strip()] += 1
    ranked = sorted(
        ((k, g) for k, g in groups.items() if len(g["ids"]) >= MERCHANT_MIN_COUNT),
        key=lambda kv: (-len(kv[1]["ids"]), kv[0]),
    )
    out = []
    for (parent_id, key), group in ranked[:MERCHANT_MAX_INSIGHTS]:
        merchant = group["titles"].most_common(1)[0][0][:120]
        existing = next(
            (
                s
                for s in suggest_categories(user=user, title=merchant, txn_type=TransactionType.EXPENSE, limit=3)
                if s["parent_id"] == parent_id and s["confidence"] >= UNCATEGORIZED_CONFIDENCE
            ),
            None,
        )
        name = existing["name"] if existing else merchant
        ids = group["ids"][:MERCHANT_MAX_MOVE]
        summary_key = "insight_merchant_existing" if existing else "insight_merchant_subcategory"
        out.append(
            {
                "key": f"merchant_subcategory:{parent_id}:{hashlib.sha1(key.encode(), usedforsecurity=False).hexdigest()[:12]}",
                "kind": "merchant_subcategory",
                "severity": "low",
                "summary": t(summary_key, locale, merchant=merchant, count=len(ids), parent=group["parent"], name=name),
                "numbers": {"count": len(ids), "parent_id": parent_id, "transaction_ids": ids[:10]},
                "actions": [
                    {
                        "type": "create_subcategory",
                        "label": t("action_create_subcategory", locale, count=len(ids), parent=group["parent"], name=name),
                        "payload": {"parent_id": parent_id, "name": name, "transaction_ids": ids},
                    }
                ],
            }
        )
    return out


def _no_budget_insight(*, user, h: dict, locale: str) -> list[dict]:
    if h["budgets"]:
        return []
    plan = propose_budget_plan(user=user, hydrated=h, max_categories=3)
    if not plan["items"] or plan["months_sampled"] == 0:
        return []
    actions = [
        {
            "type": "upsert_budget_limit",
            "label": t("action_set_budget", locale, limit=item["limit"], currency=plan["currency"], name=item["name"]),
            "payload": {
                "category_id": item["category_id"],
                "limit_amount": item["limit"],
                "currency": plan["currency"],
                "year": plan["year"],
                "month": plan["month"],
            },
        }
        for item in plan["items"]
    ]
    return [
        {
            "key": f"no_budget:{plan['year']}-{plan['month']:02d}",
            "kind": "no_budget",
            "severity": "low",
            "summary": t("insight_no_budget", locale),
            "numbers": {"currency": plan["currency"], "items": plan["items"]},
            "actions": actions,
        }
    ]


def detect_insights(*, user, locale: str | None = None, hydrated: dict | None = None) -> list[dict]:
    locale = resolve_locale(user, locale)
    h = hydrated or hydrate_context(user=user, months=2)
    found = (
        _budget_insights(h, locale)
        + _cash_insights(user=user, h=h, locale=locale)
        + _cheque_insights(user=user, h=h, locale=locale)
        + _installment_insights(user=user, h=h, locale=locale)
        + _uncategorized_insights(user=user, h=h, locale=locale)
        + _merchant_subcategory_insights(user=user, h=h, locale=locale)
        + _spike_insights(h, locale)
        + _no_budget_insight(user=user, h=h, locale=locale)
    )
    owned = proposal_owned_ids(user, [a for item in found for a in item["actions"]])  # one ownership query per model
    for item in found:
        item["actions"] = normalize_actions(user, item["actions"], owned=owned)
    found.sort(key=lambda i: (SEVERITY_ORDER[i["severity"]], i["key"]))
    return found


def _snoozed_keys(*, user, learned: dict | None = None) -> set[str]:
    """Keys closed recently; the snooze grows with how often the user dismissed that kind (learning.snooze_days)."""
    learned = learned if learned is not None else learning.insight_feedback(user=user)
    longest = settings.AGENT_DISMISS_SNOOZE_DAYS * learning.SNOOZE_MAX_FACTOR
    now = timezone.now()
    rows = AgentSuggestion.objects.filter(
        user=user,
        kind=AgentSuggestion.Kind.INSIGHT,
        status__in=[AgentSuggestion.Status.DISMISSED, AgentSuggestion.Status.CONFIRMED],
        updated_at__gte=now - timedelta(days=longest),
    ).values_list("insight_key", "status", "updated_at")
    snoozed = set()
    for key, status, updated_at in rows:
        days = settings.AGENT_DISMISS_SNOOZE_DAYS
        if status == AgentSuggestion.Status.DISMISSED:
            days = learning.snooze_days(learned.get(learning.insight_kind(key)))
        if updated_at >= now - timedelta(days=days):
            snoozed.add(key)
    return snoozed


def _why(item: dict, stats, locale: str) -> dict:
    standing = stats.standing if stats else "normal"
    return {
        "rule": t(f"why_{item['kind']}", locale),
        "facts": item["numbers"],
        "learned": stats.as_dict() if stats else {"accepts": 0, "dismisses": 0, "standing": "normal"},
        "note": t(f"why_{standing}", locale) if standing != "normal" else "",
    }


@transaction.atomic
def refresh_insights(*, user, locale: str | None = None) -> list[AgentSuggestion]:
    """Upsert live insights, expire resolved ones; returns pending insights by severity."""
    locale = resolve_locale(user, locale)
    detected = detect_insights(user=user, locale=locale)
    live_keys = {i["key"] for i in detected}
    learned = learning.insight_feedback(user=user)
    snoozed = _snoozed_keys(user=user, learned=learned)
    pending = {
        s.insight_key: s
        for s in AgentSuggestion.objects.select_for_update().filter(
            user=user, kind=AgentSuggestion.Kind.INSIGHT, status=AgentSuggestion.Status.PENDING
        )
    }
    resolved = [s.id for key, s in pending.items() if key not in live_keys]
    if resolved:
        AgentSuggestion.objects.filter(id__in=resolved).update(status=AgentSuggestion.Status.EXPIRED, updated_at=timezone.now())

    expires_at = timezone.now() + timedelta(hours=settings.AGENT_SUGGESTION_TTL_HOURS)
    refresh_before = timezone.now() + timedelta(hours=settings.AGENT_SUGGESTION_TTL_HOURS / 2)
    created = 0
    for item in detected:
        if item["key"] in snoozed:
            continue
        response = {
            "summary": item["summary"],
            "rationale": item.get("rationale", ""),
            "numbers_cited": item["numbers"],
            "severity": item["severity"],
            "insight_kind": item["kind"],
            "exclusive": bool(item.get("exclusive")),
            "why": _why(item, learned.get(item["kind"]), locale),
        }
        existing = pending.get(item["key"])
        if existing is not None:
            # write only when something changed or the expiry is getting close (no UPDATE per insight per read)
            unchanged = (
                existing.response_json == _as_stored(response)
                and existing.proposed_actions == _as_stored(item["actions"])
                and existing.locale == locale
                and existing.expires_at is not None
                and existing.expires_at > refresh_before
            )
            if not unchanged:
                existing.response_json = response
                existing.proposed_actions = item["actions"]
                existing.locale = locale
                existing.expires_at = expires_at
                existing.save(update_fields=["response_json", "proposed_actions", "locale", "expires_at", "updated_at"])
            continue
        suggestion = AgentSuggestion.objects.create(
            user=user,
            kind=AgentSuggestion.Kind.INSIGHT,
            intent=AgentSuggestion.Intent.GENERAL,
            insight_key=item["key"],
            response_json=response,
            risk_level=item["severity"],
            proposed_actions=item["actions"],
            locale=locale,
            expires_at=expires_at,
        )
        created += 1
        log_event(
            audit_constants.AGENT_SUGGESTION_CREATED,
            user=user,
            metadata={"suggestion_id": suggestion.id, "kind": "insight", "insight": item["kind"]},
        )
    live = list(
        AgentSuggestion.objects.filter(
            user=user, kind=AgentSuggestion.Kind.INSIGHT, status=AgentSuggestion.Status.PENDING, insight_key__in=live_keys - snoozed
        )
    )
    # severity first; within it what this user acts on comes first and what they keep dismissing comes last
    live.sort(key=lambda s: (SEVERITY_ORDER.get(s.risk_level, 3), _rank(learned, s.insight_key), s.insight_key))
    return live


def _as_stored(value):
    """What a JSONField gives back after a save (Decimal / date → str), so "unchanged" compares like with like."""
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder))


def _rank(learned: dict, key: str) -> int:
    stats = learned.get(learning.insight_kind(key))
    return learning.RANK[stats.standing] if stats else learning.RANK["normal"]


# ---------------------------------------------------------------- proactive alerts

ALERT_SOURCE = "agent_insight"  # Reminder.source_type of an insight pushed out by the background job


def alert_new_insights(*, user) -> int:
    """Background twin of the home strip: refresh insights and turn the important new ones into reminders.

    The user controls it (UserSettings.insight_alerts: off | high | medium); each insight key alerts once
    (dedupe_key), snoozed / resolved insights never alert, and delivery is the reminder pipeline (always
    in-app; e-mail / webhook only once the operator configures them). Nothing is written to the ledger.
    """
    from apps.dues.services.reminders import ensure_reminder
    from apps.settings_app.models import UserSettings

    prefs = UserSettings.objects.filter(user=user).first()
    level = prefs.insight_alerts if prefs else UserSettings.InsightAlerts.HIGH
    if level == UserSettings.InsightAlerts.OFF:
        return 0
    threshold = SEVERITY_ORDER[level]
    now = timezone.now()
    created = 0
    learned = learning.insight_feedback(user=user)
    for suggestion in refresh_insights(user=user):
        stats = learned.get(learning.insight_kind(suggestion.insight_key))
        if not learning.alert_allowed(stats=stats, severity_rank=SEVERITY_ORDER.get(suggestion.risk_level, 3), threshold_rank=threshold):
            continue
        response = suggestion.response_json or {}
        created += ensure_reminder(
            user=user,
            dedupe_key=f"insight:{suggestion.insight_key}"[:96],
            title=(response.get("summary") or suggestion.insight_key)[:200],
            note=(response.get("rationale") or "")[:2000],
            due_at=now,
            source_type=ALERT_SOURCE,
            source_id=suggestion.id,
        )
    if created:
        log_event(audit_constants.AGENT_INSIGHTS_ALERTED, user=user, metadata={"count": created, "level": level})
    return created


def close_insight_alerts(*, user, suggestion_id: int) -> int:
    """Once the user acts on (or dismisses) an insight, its alert is done too."""
    from apps.dues.models import Reminder

    return Reminder.objects.filter(user=user, source_type=ALERT_SOURCE, source_id=suggestion_id, is_done=False).update(
        is_done=True, updated_at=timezone.now()
    )


def alert_insights_all(*, active_days: int = 90, now=None) -> int:
    """
    Users with recent activity or open dues; the agent switch and each user's preference still apply.
    Runs hourly; a user is alerted only at AGENT_ALERT_LOCAL_HOURS of their own clock (empty list = every run).
    """
    from django.contrib.auth import get_user_model
    from django.db.models import Q

    if not settings.AGENT_ENABLED:
        return 0
    now = now or timezone.now()
    since = timezone.localdate() - timedelta(days=active_days)
    users = (
        get_user_model()
        .objects.filter(is_active=True)
        .filter(Q(transactions__occurred_on__gte=since) | Q(installments__isnull=False) | Q(cheques__isnull=False))
        .distinct()
    )
    hours = set(settings.AGENT_ALERT_LOCAL_HOURS)
    return sum(alert_new_insights(user=u) for u in users.iterator() if not hours or local_hour(u, now) in hours)


def local_hour(user, now) -> int:
    """The hour on the user's clock (User.timezone; TIME_ZONE when unset or unknown)."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        tz = ZoneInfo(getattr(user, "timezone", "") or settings.TIME_ZONE)
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo(settings.TIME_ZONE)
    return now.astimezone(tz).hour
