"""
Deterministic answers for "Ask LedgerMind" — the no-LLM path of the `ask` route (ADR 0002).

The LLM tool loop answers anything when configured; without it (or when it fails) these answer the
common questions straight from the user's data, in their language:
- balance:  accounts, totals per currency, net worth when every currency has a rate;
- dues:     what I pay / receive in the next 30 days (cheques, installment steps) + party balances;
- budget:   this month's budgets with progress, how the budget rules work, raise / shift proposals;
- category: one of the user's own categories this month vs last month, its biggest items and budget.
Anything else falls back to the month summary. Every write stays a proposal (registry actions).
"""

from __future__ import annotations

import re
from collections import defaultdict
from decimal import Decimal

from apps.agent_ui.services.i18n import t
from apps.ledger.models import Category

TOPICS = ("balance", "dues", "budget", "category", "month")
DUES_DAYS = 30
_ARABIC_SCRIPT = re.compile(r"[؀-ۿ]")

_BUDGET_WORDS = ("budget", "limit", "بودجه", "سقف", "бюджет", "лимит", "բյուջե")
_DUES_WORDS = (
    "due", "upcoming", "bills", "cheque", "installment", "owe", "owes", "payments", "debt",
    "سررسید", "قسط", "اقساط", "چک", "بدهی", "طلب", "بدهکار", "طلبکار",
    "предстоящ", "платеж", "платёж", "чек", "рассрочк", "взнос", "долг", "должен", "должн",
    "վճարում", "ապառիկ", "չեկ", "պարտք",
)
_BALANCE_WORDS = (
    "balance", "net worth", "how much money", "how much do i have", "my accounts",
    "موجودی", "پول دارم", "دارایی خالص", "چقدر پول",
    "баланс", "остат", "сколько денег", "сколько у меня",
    "մնացորդ", "հաշվեկշիռ", "որքան գումար",
)


def _mentions(low: str, words) -> bool:
    """Persian: substring (suffixes attach); others: word start, so Russian stems match their endings."""
    for w in words:
        if _ARABIC_SCRIPT.search(w):
            if w in low:
                return True
        elif re.search(rf"(?<!\w){re.escape(w)}", low):
            return True
    return False


def names_in(low: str, name: str) -> bool:
    """Whole-word match ("Rent" is not in "current"); Persian names keep substring matching (attached suffixes)."""
    name = name.lower().strip()
    if len(name) < 3:
        return False
    if _ARABIC_SCRIPT.search(name):
        return name in low
    return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", low) is not None


def _named_category(low: str, *, user) -> Category | None:
    """The user's own category named in the message (longest name wins: "Food & Dining" over "Food")."""
    hits = [c for c in Category.objects.filter(user=user) if names_in(low, c.name)]
    return max(hits, key=lambda c: len(c.name)) if hits else None


def detect_topic(message: str, *, user) -> tuple[str, Category | None]:
    from apps.agent_ui.services.capture import normalize_digits

    low = normalize_digits(message or "").lower()
    if _mentions(low, _BUDGET_WORDS):
        return "budget", _named_category(low, user=user)
    if _mentions(low, _DUES_WORDS):
        return "dues", None
    if _mentions(low, _BALANCE_WORDS):
        return "balance", None
    category = _named_category(low, user=user)
    if category is not None:
        return "category", category
    return "month", None


def _money(rows: dict[str, Decimal]) -> str:
    return ", ".join(f"{amount.quantize(Decimal('0.01'))} {ccy}" for ccy, amount in sorted(rows.items()))


def _answer(topic: str, summary: str, lines: list[str], numbers: dict, actions: list | None = None) -> dict:
    return {
        "summary": summary,
        "rationale": "\n".join(line for line in lines if line),
        "numbers_cited": {"topic": topic, **numbers},
        "proposed_actions": actions or [],
    }


# ---------------------------------------------------------------- balance


def balance_answer(*, user, locale: str) -> dict:
    from apps.ledger.services import fx as fx_services
    from apps.ledger.services.accounts import home_currency, list_accounts, total_balance_by_currency

    accounts = list(list_accounts(user=user))
    if not accounts:
        return _answer("balance", t("ask_no_accounts", locale), [], {"accounts": []})
    totals = total_balance_by_currency(user=user)
    primary = home_currency(user=user, totals=totals)
    net_worth = fx_services.net_worth(totals=totals, currency=primary)  # {currency, amount, as_of} | None
    lines = [f"{a.name}: {a.balance} {a.currency}" for a in accounts]
    if net_worth and len(totals) > 1:
        lines.append(t("ask_net_worth", locale, amount=net_worth["amount"], currency=net_worth["currency"]))
    numbers = {
        "balances_by_currency": {k: str(v) for k, v in totals.items()},
        "net_worth": net_worth,
        "primary_currency": primary,
        "accounts": [{"id": a.id, "name": a.name, "balance": str(a.balance), "currency": a.currency} for a in accounts],
    }
    return _answer("balance", t("ask_balance", locale, totals=_money(totals)), lines, numbers)


# ---------------------------------------------------------------- dues


def dues_answer(*, user, locale: str, days: int = DUES_DAYS) -> dict:
    from apps.agent_ui.services.hydrate import dues_schedule
    from apps.dues.models import Party

    payables = dues_schedule(user=user, direction="payable", days=days)
    receivables = dues_schedule(user=user, direction="receivable", days=days)
    parties = [p for p in Party.objects.filter(user=user).exclude(balance=0).order_by("name")]

    def totals(items):
        out: dict[str, Decimal] = defaultdict(Decimal)
        for i in items:
            out[i["currency"]] += Decimal(i["amount"])
        return dict(out)

    lines = [f"{i['due_date']} · {i['label']}: {i['amount']} {i['currency']}" for i in payables]
    if receivables:
        lines.append(t("ask_receivables", locale, count=len(receivables), totals=_money(totals(receivables))))
        lines += [f"{i['due_date']} · {i['label']}: +{i['amount']} {i['currency']}" for i in receivables]
    for p in parties:  # Party.balance > 0: they owe me; < 0: I owe them
        key = "ask_party_owes_you" if p.balance > 0 else "ask_party_you_owe"
        lines.append(t(key, locale, name=p.name, amount=abs(p.balance), currency=p.currency))
    if payables:
        summary = t("ask_dues", locale, count=len(payables), days=days, totals=_money(totals(payables)))
    else:
        summary = t("ask_no_dues", locale, days=days)
    actions = [
        {
            "type": "suggest_link_cash",
            "label": f"{i['label']} · {i['due_date']}",
            "payload": {"cheque_id": i["id"]} if i["kind"] == "cheque" else {"plan_id": i["id"]},
        }
        for i in payables[:2]
    ]
    numbers = {
        "days": days,
        "payables": payables,
        "receivables": receivables,
        "parties": [{"id": p.id, "name": p.name, "balance": str(p.balance), "currency": p.currency} for p in parties],
    }
    return _answer("dues", summary, lines, numbers, actions)


# ---------------------------------------------------------------- budget


def budget_rules(*, user, locale: str, year: int, month: int) -> dict:
    """How the user's budgets work right now — the settings touchpoint and the `budget` ask topic."""
    from apps.budget.services.budget import month_budget_progress

    budgets = month_budget_progress(user=user, year=year, month=month)
    rules = [
        t("budget_rule_children", locale),
        t("budget_rule_currency", locale),
        *(t("budget_rule_account", locale, name=b["category_name"], account=b["account_name"]) for b in budgets if b["account_id"]),
        t("budget_rule_pace", locale),
        t("budget_rule_actions", locale),
    ]
    return {"year": year, "month": month, "rules": rules, "budgets": budgets}


def budget_answer(*, user, locale: str, year: int, month: int, category: Category | None = None) -> dict:
    from apps.agent_ui.services.budget_planner import plan_actions, propose_budget_plan
    from apps.agent_ui.services.insights import _raise_limit_action, _shift_limit_action

    info = budget_rules(user=user, locale=locale, year=year, month=month)
    budgets = info["budgets"]
    if category is not None:
        focus = [b for b in budgets if b["category_id"] in (category.id, category.parent_id)]
        budgets = focus or budgets
    period = f"{year}-{month:02d}"
    if not budgets:
        plan = propose_budget_plan(user=user, year=year, month=month, max_categories=3)
        return _answer("budget", t("ask_no_budgets", locale, period=period), info["rules"], {"budgets": [], "rules": info["rules"]}, plan_actions(plan, locale))
    over = [b for b in budgets if b["over_limit"]]
    pace = [b for b in budgets if not b["over_limit"] and b["projected_over_limit"]]
    lines = [
        t("budget_line", locale, name=b["category_name"], spent=b["spent"], limit=b["limit_amount"], currency=b["currency"], percent=round(b["progress"] * 100))
        for b in budgets
    ]
    actions = []
    for b in over + pace:
        actions += list(filter(None, [_raise_limit_action(b, locale), _shift_limit_action(b, info["budgets"], locale)]))
    summary = t("ask_budget_status", locale, count=len(budgets), period=period, over=len(over), pace=len(pace))
    return _answer("budget", summary, lines + info["rules"], {"budgets": budgets, "rules": info["rules"]}, actions[:4])


# ---------------------------------------------------------------- category


def category_answer(*, user, locale: str, category: Category, year: int, month: int, currency: str | None = None) -> dict:
    from apps.budget.services.budget import month_budget_progress
    from apps.reports.services.aggregates import category_drill, shift_month

    cur = category_drill(user=user, category_id=category.id, year=year, month=month, currency=currency)
    py, pm = shift_month(year, month, -1)
    prev = category_drill(user=user, category_id=category.id, year=py, month=pm, currency=cur["currency"])
    total, before = Decimal(cur["total"]), Decimal(prev["total"])
    change = total - before
    biggest = sorted(cur["transactions"], key=lambda r: Decimal(r["amount"]), reverse=True)[:3]
    lines = []
    if biggest:
        lines.append(t("ask_top_items", locale, items=", ".join(f"{r['title'] or '—'} {r['amount']}" for r in biggest)))
    ids = {category.id, category.parent_id}
    for b in month_budget_progress(user=user, year=year, month=month):
        if b["category_id"] in ids and b["currency"] == cur["currency"]:
            lines.append(t("budget_line", locale, name=b["category_name"], spent=b["spent"], limit=b["limit_amount"], currency=b["currency"], percent=round(b["progress"] * 100)))
    summary = t(
        "ask_category_spend",
        locale,
        name=category.name,
        amount=cur["total"],
        currency=cur["currency"],
        period=f"{year}-{month:02d}",
        change=f"{'+' if change >= 0 else ''}{change}",
        count=len(cur["transactions"]),
    )
    action = {
        "type": "open_category_drill",
        "label": t("action_drill", locale, name=category.name),
        "payload": {"category_id": category.id, "year": year, "month": month},
    }
    numbers = {"category_id": category.id, "total": cur["total"], "previous_total": prev["total"], "currency": cur["currency"], "count": len(cur["transactions"])}
    return _answer("category", summary, lines, numbers, [action])
