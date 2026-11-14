from io import BytesIO

from openpyxl import Workbook

from apps.reports.services.pdf_statement import build_statement_context


def render_statement_xlsx(*, user, year: int, month: int) -> bytes:
    ctx = build_statement_context(user=user, year=year, month=month)
    wb = Workbook()

    summary = wb.active
    summary.title = "Summary"
    summary.append(["LedgerMind monthly statement"])
    summary.append(["Person", ctx["person"]["name"], ctx["person"]["email"]])
    summary.append(["Period", ctx["period"]])
    summary.append([])
    summary.append(["Income", ctx["totals"]["income"]])
    summary.append(["Expense", ctx["totals"]["expense"]])
    summary.append(["Net", ctx["totals"]["net"]])
    summary.append(["Transactions", ctx["totals"]["txn_count"]])

    acc = wb.create_sheet("Accounts")
    acc.append(["Name", "Kind", "Bank", "Balance", "Currency"])
    for a in ctx["accounts"]:
        acc.append([a["name"], a["kind"], a.get("bank_label") or "", a["balance"], a["currency"]])

    cat = wb.create_sheet("Categories")
    cat.append(["Category", "Amount", "Percent"])
    for b in ctx["breakdown"]:
        cat.append([b["name"], b["amount"], b["percent"]])

    tx = wb.create_sheet("Transactions")
    tx.append(["Date", "Type", "Title", "Category", "Account", "Amount", "Currency"])
    for t in ctx["transactions"]:
        tx.append([t["date"], t["type"], t["title"], t["category"], t["account"], f"{t['sign']}{t['amount']}", t["currency"]])

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
