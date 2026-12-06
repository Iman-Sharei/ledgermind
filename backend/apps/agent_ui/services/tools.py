"""LangChain tools closed over ONE authenticated user (no user id argument exists).

Read tools return the user's own data. The single write-shaped tool, `propose_action`, only stages a
validated proposal; the user's confirm (a separate HTTP call) is what applies it.
"""

from __future__ import annotations

import json
from typing import Any

from langchain_core.tools import tool

from apps.agent_ui.services.hydrate import (
    cash_balances,
    hydrate_context,
    obligations_window,
    open_installments,
    overdue_cheques,
    upcoming_cheques,
)
from apps.agent_ui.services.profile_builder import get_or_build_profile
from apps.budget.services import budget as budget_services
from apps.ledger.services.categories import list_categories as list_category_tree
from apps.ledger.services.queries import filter_transactions
from apps.reports.services.aggregates import month_report

MAX_TOOL_CHARS = 6000


def _dumps(data: Any) -> str:
    text = json.dumps(data, ensure_ascii=False, default=str)
    return text if len(text) <= MAX_TOOL_CHARS else text[:MAX_TOOL_CHARS] + '…"truncated"'


def _valid_period(year: int, month: int) -> bool:
    return 2000 <= int(year) <= 2100 and 1 <= int(month) <= 12


def make_read_tools(*, user):
    """LangChain tools scoped to one authenticated user (read-only)."""

    @tool
    def get_spend_profile() -> str:
        """Return the user's compressed 1–2 month spend style profile (per currency)."""
        profile = get_or_build_profile(user=user)
        return _dumps(
            {
                "ready": profile.ready,
                "months_covered": profile.months_covered,
                "profile": profile.profile_json,
                "computed_at": profile.computed_at.isoformat() if profile.computed_at else None,
            }
        )

    @tool
    def get_month_report(year: int, month: int, kind: str = "expense", currency: str = "") -> str:
        """Month income/expense totals for one currency, category breakdown and per-currency table."""
        if not _valid_period(year, month):
            return _dumps({"error": "invalid period"})
        kind = kind if kind in ("expense", "income") else "expense"
        return _dumps(month_report(user=user, year=int(year), month=int(month), kind=kind, currency=currency or None))

    @tool
    def get_budget_progress(year: int, month: int) -> str:
        """Budget limits vs spent (and month-end projection) for a calendar month."""
        if not _valid_period(year, month):
            return _dumps({"error": "invalid period"})
        return _dumps(budget_services.month_budget_progress(user=user, year=int(year), month=int(month)))

    @tool
    def list_open_installments() -> str:
        """Open installment plans with remaining payments and next due date."""
        return _dumps(open_installments(user=user))

    @tool
    def list_upcoming_cheques(within_days: int = 45) -> str:
        """Open cheques due in the next N days, plus overdue ones."""
        return _dumps({"upcoming": upcoming_cheques(user=user, within_days=int(within_days)), "overdue": overdue_cheques(user=user)})

    @tool
    def get_cash_balances() -> str:
        """Cash account balances (tracked accounts only carry a meaningful balance)."""
        return _dumps(cash_balances(user=user))

    @tool
    def get_obligations(days: int = 30) -> str:
        """Payable / receivable amounts due within N days, per currency."""
        return _dumps(obligations_window(user=user, days=max(1, min(int(days), 120))))

    @tool
    def search_transactions(query: str, limit: int = 20) -> str:
        """Search the user's transactions by title, note, category or party name (newest first)."""
        rows = filter_transactions(user=user, filters={"q": str(query)[:100]})[: max(1, min(int(limit), 50))]
        return _dumps(
            [
                {
                    "id": r.id,
                    "type": r.type,
                    "amount": str(r.amount),
                    "currency": r.currency,
                    "title": r.title,
                    "category": r.category.name if r.category else None,
                    "occurred_on": r.occurred_on.isoformat(),
                }
                for r in rows
            ]
        )

    @tool
    def list_categories(kind: str = "expense") -> str:
        """The user's own category tree (ids + names) for `expense` or `income`; use these ids in proposals."""
        kind = kind if kind in ("expense", "income") else "expense"
        return _dumps(
            [
                {"id": c.id, "name": c.name, "children": [{"id": ch.id, "name": ch.name} for ch in c.children.all()]}
                for c in list_category_tree(user=user, kind=kind)
            ]
        )

    @tool
    def get_full_hydrate(months: int = 2) -> str:
        """Bundle of recent months, budgets, balances, installments, cheques and obligations."""
        return _dumps(hydrate_context(user=user, months=int(months)))

    return [
        get_spend_profile,
        get_month_report,
        get_budget_progress,
        list_open_installments,
        list_upcoming_cheques,
        get_cash_balances,
        get_obligations,
        search_transactions,
        list_categories,
        get_full_hydrate,
    ]


def make_propose_tool(*, user, staged: list, locale: str = "en"):
    """Stage-only write tool: validated against the action registry now, applied only on the user's confirm."""
    from langchain_core.tools import StructuredTool

    from apps.agent_ui.services.actions import LLM_ORIGIN, MAX_ACTIONS, describe_actions, validate_proposal

    def propose_action(action: str, payload: dict, label: str = "") -> str:
        if len(staged) >= MAX_ACTIONS:
            return _dumps({"ok": False, "errors": [f"at most {MAX_ACTIONS} proposals per answer"]})
        raw = {"type": action, "payload": payload, "label": label, "origin": LLM_ORIGIN}
        clean, errors = validate_proposal(user, raw, locale=locale)
        if errors:
            return _dumps({"ok": False, "errors": errors})
        staged.append(clean)
        return _dumps({"ok": True, "staged": len(staged), "note": "staged for the user to confirm; nothing applied yet"})

    return StructuredTool.from_function(
        func=propose_action,
        name="propose_action",
        description=(
            "Stage ONE change for the user to confirm; nothing is applied now. Use only ids that appear in the "
            "context or in tool results. If the result lists errors, fix the payload and call again.\n"
            "Action types:\n" + describe_actions()
        ),
    )
