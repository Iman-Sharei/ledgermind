from io import BytesIO

from openpyxl import Workbook

from apps.reports.services.pdf_statement import build_statement_context


def _cell(value):
    """Neutralise spreadsheet formula injection from user-typed titles (=, +, -, @ prefixes)."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def render_statement_xlsx(*, user, year: int, month: int, currency: str | None = None, account_id: int | None = None) -> bytes:
    ctx = build_statement_context(user=user, year=year, month=month, currency=currency, account_id=account_id)
    wb = Workbook()

    summary = wb.active
    summary.title = "Summary"
    summary.append(["LedgerMind monthly statement"])
    summary.append(["Person", _cell(ctx["person"]["name"]), ctx["person"]["email"]])
    summary.append(["Period", ctx["period"]])
    summary.append(["Currency", ctx["totals"]["currency"]])
    summary.append([])
    summary.append(["Income", ctx["totals"]["income"]])
    summary.append(["Expense", ctx["totals"]["expense"]])
    summary.append(["Net", ctx["totals"]["net"]])
    summary.append(["Transactions", ctx["totals"]["txn_count"]])

    acc = wb.create_sheet("Accounts")
    acc.append(["Name", "Kind", "Bank", "Balance", "Currency"])
    for a in ctx["accounts"]:
        acc.append([_cell(a["name"]), a["kind"], _cell(a.get("bank_label") or ""), a["balance"], a["currency"]])

    by_ccy = wb.create_sheet("By currency")
    by_ccy.append(["Currency", "Income", "Expense", "Net"])
    for c in ctx["currency_summary"]:
        by_ccy.append([c["currency"], c["income"], c["expense"], c["net"]])

    cat = wb.create_sheet("Categories")
    cat.append(["Category", "Amount", "Percent"])
    for b in ctx["breakdown"]:
        cat.append([_cell(b["name"]), b["amount"], b["percent"]])

    tx = wb.create_sheet("Transactions")
    tx.append(["Date", "Type", "Title", "Category", "Account", "Amount", "Currency"])
    for t in ctx["transactions"]:
        tx.append(
            [
                t["date"],
                t["type"],
                _cell(t["title"]),
                _cell(t["category"]),
                _cell(t["account"]),
                f"{t['sign']}{t['amount']}",
                t["currency"],
            ]
        )

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
