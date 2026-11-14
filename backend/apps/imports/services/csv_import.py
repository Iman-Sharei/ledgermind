import csv
import io
from datetime import datetime
from decimal import Decimal

from apps.ledger.services.transactions import create_expense_income


def import_transactions_csv(*, user, account_id: int, raw: str) -> dict:
    """
    Expected CSV headers: date,amount,type,title,note
    type: expense|income
    date: YYYY-MM-DD
    """
    reader = csv.DictReader(io.StringIO(raw))
    created = 0
    errors: list[str] = []
    for i, row in enumerate(reader, start=2):
        try:
            occurred_on = datetime.strptime(row["date"].strip(), "%Y-%m-%d").date()
            amount = Decimal(row["amount"].strip())
            txn_type = row["type"].strip().lower()
            create_expense_income(
                user=user,
                txn_type=txn_type,
                amount=amount,
                account_id=account_id,
                occurred_on=occurred_on,
                title=row.get("title", "").strip(),
                note=row.get("note", "").strip(),
            )
            created += 1
        except Exception as exc:
            errors.append(f"row {i}: {exc}")
    return {"created": created, "errors": errors}
