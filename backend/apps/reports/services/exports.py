from actlog import log_event

from apps.reports.services.excel_export import render_statement_xlsx
from apps.reports.services.pdf_statement import render_statement_pdf
from apps.utils import audit_constants


def export_statement(
    *, user, year: int, month: int, fmt: str, currency: str | None = None, account_id: int | None = None
) -> tuple[bytes, str, str]:
    """Render a monthly statement (all accounts, or one); returns (payload, content_type, filename). Audited."""
    from apps.billing.services.subscriptions import require_feature

    require_feature(user, "export")
    if fmt == "pdf":
        payload = render_statement_pdf(user=user, year=year, month=month, currency=currency, account_id=account_id)
        content_type = "application/pdf"
    else:
        fmt = "xlsx"
        payload = render_statement_xlsx(user=user, year=year, month=month, currency=currency, account_id=account_id)
        content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    log_event(
        audit_constants.REPORTS_STATEMENT_EXPORTED,
        user=user,
        metadata={"year": year, "month": month, "format": fmt, "account_id": account_id},
    )
    return payload, content_type, f"ledgermind-statement-{year}-{month:02d}.{fmt}"
