"""Clean atrip-style monthly financial statement PDF (HTML → WeasyPrint)."""

from __future__ import annotations

from datetime import date

from django.db.models import Q
from django.utils import timezone

from apps.ledger.models import AccountBook, Transaction, TransactionType
from apps.reports.services.aggregates import month_report, totals_by_currency


def build_statement_context(*, user, year: int, month: int, currency: str | None = None, account_id: int | None = None) -> dict:
    report_expense = month_report(user=user, year=year, month=month, kind="expense", currency=currency, account_id=account_id)
    report_currency = report_expense["currency"]
    report_income = month_report(user=user, year=year, month=month, kind="income", currency=report_currency, account_id=account_id)
    account_qs = AccountBook.objects.filter(user=user, is_archived=False)
    if account_id:  # month_report already checked that the account is the user's
        account_qs = AccountBook.objects.filter(user=user, id=account_id)
    accounts = list(account_qs.values("name", "currency", "balance", "kind", "bank_label", "track_balance"))
    for a in accounts:
        a["balance"] = str(a["balance"]) if a.pop("track_balance") else "—"

    txns = Transaction.objects.filter(user=user, occurred_on__year=year, occurred_on__month=month)
    if account_id:  # its own rows plus transfers in or out of it
        txns = txns.filter(Q(account_id=account_id) | Q(from_account_id=account_id) | Q(to_account_id=account_id))
    txns = txns.select_related("account", "category", "from_account", "to_account", "party").order_by("occurred_on", "id")
    rows = []
    for t in txns:
        if t.type == TransactionType.TRANSFER:
            account_label = f"{t.from_account.name if t.from_account else '?'} → {t.to_account.name if t.to_account else '?'}"
            sign = "↔"
        else:
            account_label = t.account.name if t.account else "—"
            outbound = t.type == TransactionType.EXPENSE or (
                t.type == TransactionType.PARTY_TRANSFER and t.source_type == "party_pay"
            )
            sign = "−" if outbound else "+"
        rows.append(
            {
                "date": t.occurred_on.isoformat(),
                "type": t.type,
                "title": t.title or t.type,
                "category": t.category.name if t.category else (t.party.name if t.party else "—"),
                "account": account_label,
                "amount": str(t.amount),
                "currency": t.currency,
                "sign": sign,
            }
        )

    # Income/expense only: opening balances and transfers are not P&L.
    currency_summary = [
        {"currency": ccy, **{k: v for k, v in vals.items() if k != "count"}}
        for ccy, vals in totals_by_currency(user=user, year=year, month=month, account_id=account_id).items()
    ]

    period_label = date(year, month, 1).strftime("%B %Y")
    return {
        "brand": "LedgerMind",
        "generated_at": timezone.localtime().strftime("%Y-%m-%d %H:%M"),
        "period": period_label,
        "year": year,
        "month": month,
        "currency": report_currency,
        "person": {
            "name": user.display_name or user.email.split("@")[0],
            "email": user.email,
            "locale": user.locale,
            "display_currency": user.display_currency,
        },
        "totals": {
            "currency": report_currency,
            "income": report_income["income_total"],
            "expense": report_expense["expense_total"],
            "net": report_expense["net"],
            "txn_count": report_expense["transaction_count"],
        },
        "currency_summary": currency_summary,
        "accounts": accounts,
        "breakdown": report_expense["breakdown"],
        "transactions": rows,
    }


STATEMENT_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<style>
  @page { size: A4; margin: 18mm 16mm; }
  * { box-sizing: border-box; }
  body { font-family: DejaVu Sans, Helvetica, Arial, sans-serif; color: #14233A; font-size: 10.5px; line-height: 1.45; }
  h1 { font-size: 22px; margin: 0 0 4px; letter-spacing: -0.02em; }
  h2 { font-size: 12px; margin: 18px 0 8px; text-transform: uppercase; letter-spacing: 0.06em; color: #5C6B7A; border-bottom: 1px solid #E8EEF3; padding-bottom: 4px; }
  .muted { color: #5C6B7A; }
  .header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 16px; }
  .brand { color: #E36A2E; font-weight: 700; font-size: 13px; text-transform: uppercase; letter-spacing: 0.08em; }
  .pill { display: inline-block; background: #F4F6F8; border-radius: 6px; padding: 8px 12px; margin-right: 8px; margin-bottom: 8px; min-width: 110px; }
  .pill .lbl { font-size: 9px; color: #5C6B7A; text-transform: uppercase; }
  .pill .val { font-size: 14px; font-weight: 700; margin-top: 2px; }
  table { width: 100%; border-collapse: collapse; }
  th { text-align: left; font-size: 9px; text-transform: uppercase; letter-spacing: 0.04em; color: #5C6B7A; padding: 6px 4px; border-bottom: 1px solid #D8DEE6; }
  td { padding: 6px 4px; border-bottom: 1px solid #EEF1F4; vertical-align: top; }
  td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
  .expense { color: #C45C3E; }
  .income { color: #1F8A5B; }
  .footer { margin-top: 22px; font-size: 9px; color: #8A96A3; }
  .person-box { background: #F4F6F8; border-radius: 8px; padding: 10px 12px; }
</style>
</head>
<body>
  <div class="header">
    <div>
      <div class="brand">{{ brand }}</div>
      <h1>Monthly statement</h1>
      <div class="muted">{{ period }}</div>
    </div>
    <div class="person-box">
      <div><strong>{{ person.name }}</strong></div>
      <div class="muted">{{ person.email }}</div>
      <div class="muted">Display currency: {{ person.display_currency }} · Locale: {{ person.locale }}</div>
    </div>
  </div>

  <h2>Period summary ({{ totals.currency }})</h2>
  <div>
    <div class="pill"><div class="lbl">Income</div><div class="val income">+{{ totals.income }}</div></div>
    <div class="pill"><div class="lbl">Expense</div><div class="val expense">−{{ totals.expense }}</div></div>
    <div class="pill"><div class="lbl">Net</div><div class="val">{{ totals.net }}</div></div>
    <div class="pill"><div class="lbl">Transactions</div><div class="val">{{ totals.txn_count }}</div></div>
  </div>

  {% if currency_summary %}
  <h2>By currency</h2>
  <table>
    <thead><tr><th>Currency</th><th class="num">Income</th><th class="num">Expense</th><th class="num">Net</th></tr></thead>
    <tbody>
    {% for c in currency_summary %}
      <tr>
        <td>{{ c.currency }}</td>
        <td class="num income">{{ c.income }}</td>
        <td class="num expense">{{ c.expense }}</td>
        <td class="num">{{ c.net }}</td>
      </tr>
    {% endfor %}
    </tbody>
  </table>
  {% endif %}

  <h2>Accounts</h2>
  <table>
    <thead><tr><th>Account</th><th>Type</th><th>Bank</th><th class="num">Balance</th><th>CCY</th></tr></thead>
    <tbody>
    {% for a in accounts %}
      <tr>
        <td>{{ a.name }}</td>
        <td>{{ a.kind }}</td>
        <td>{{ a.bank_label|default:"—" }}</td>
        <td class="num">{{ a.balance }}</td>
        <td>{{ a.currency }}</td>
      </tr>
    {% empty %}
      <tr><td colspan="5" class="muted">No accounts</td></tr>
    {% endfor %}
    </tbody>
  </table>

  {% if breakdown %}
  <h2>Expense by category</h2>
  <table>
    <thead><tr><th>Category</th><th class="num">Amount</th><th class="num">Share</th></tr></thead>
    <tbody>
    {% for b in breakdown %}
      <tr>
        <td>{{ b.name }}</td>
        <td class="num">{{ b.amount }}</td>
        <td class="num">{{ b.percent|floatformat:1 }}%</td>
      </tr>
    {% endfor %}
    </tbody>
  </table>
  {% endif %}

  <h2>Transactions</h2>
  <table>
    <thead>
      <tr>
        <th>Date</th><th>Type</th><th>Title</th><th>Category</th><th>Account</th>
        <th class="num">Amount</th><th>CCY</th>
      </tr>
    </thead>
    <tbody>
    {% for t in transactions %}
      <tr>
        <td>{{ t.date }}</td>
        <td>{{ t.type }}</td>
        <td>{{ t.title }}</td>
        <td>{{ t.category }}</td>
        <td>{{ t.account }}</td>
        <td class="num {% if t.sign == '−' %}expense{% elif t.sign == '+' %}income{% endif %}">{{ t.sign }}{{ t.amount }}</td>
        <td>{{ t.currency }}</td>
      </tr>
    {% empty %}
      <tr><td colspan="7" class="muted">No transactions in this period</td></tr>
    {% endfor %}
    </tbody>
  </table>

  <div class="footer">
    Generated by LedgerMind on {{ generated_at }}. Simple personal finance statement — not a bank document.
  </div>
</body>
</html>
"""


def _deny_url_fetcher(url, *args, **kwargs):
    """The statement is self-contained; never let WeasyPrint fetch file:// or network URLs."""
    raise ValueError(f"External resource blocked: {url[:80]}")


def render_statement_pdf(*, user, year: int, month: int, currency: str | None = None, account_id: int | None = None) -> bytes:
    from django.template import Context, Template
    from weasyprint import HTML

    ctx = build_statement_context(user=user, year=year, month=month, currency=currency, account_id=account_id)
    html = Template(STATEMENT_HTML).render(Context(ctx))  # autoescape on: titles cannot inject markup
    return HTML(string=html, url_fetcher=_deny_url_fetcher).write_pdf()
