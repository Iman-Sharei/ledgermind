"""
CSV → ledger import.

Columns (header names are case-insensitive): date, amount, type, [title], [note], [category]
- date: YYYY-MM-DD or YYYY/MM/DD
- amount: digits in Latin/Persian/Arabic script, thousands separators allowed; sign ignored
- type: expense|income (also خرج / دخل)
- category: name of one of the user's categories (parent or child) of the matching kind

Two-step flow (web): a dry run with auto_categorize returns every row with its category (from the file, or an
agent suggestion with its confidence) and flags duplicates; the user confirms/changes each row's category and the
real import sends them back as ``category_overrides`` (CSV line → category id, or None for uncategorized).
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime

from actlog import log_event
from django.conf import settings
from django.db import transaction

from apps.ledger.models import AccountBook, Category, Transaction, TransactionType
from apps.ledger.services.transactions import create_expense_income
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import AppError, CodedAPIException, ResourceNotFoundError
from apps.utils.money import positive_money

REQUIRED_COLUMNS = ("date", "amount", "type")
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_TYPE_ALIASES = {
    "expense": TransactionType.EXPENSE,
    "خرج": TransactionType.EXPENSE,
    "هزینه": TransactionType.EXPENSE,
    "income": TransactionType.INCOME,
    "دخل": TransactionType.INCOME,
    "درآمد": TransactionType.INCOME,
}


class RowError(Exception):
    def __init__(self, message: str, code: str = error_codes.VALIDATION_ERROR):
        super().__init__(message)
        self.code = code


def normalize_amount(raw: str) -> str:
    text = (raw or "").translate(_DIGITS).strip()
    for sep in (",", "٬", "'", " ", " ", " "):
        text = text.replace(sep, "")
    text = text.replace("٫", ".").lstrip("+-−")
    return text


def parse_date(raw: str) -> date:
    text = (raw or "").translate(_DIGITS).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise RowError(f"Unrecognised date {raw!r}; use YYYY-MM-DD.")


def parse_type(raw: str) -> str:
    key = (raw or "").strip().lower()
    if key not in _TYPE_ALIASES:
        raise RowError(f"Unknown type {raw!r}; use expense or income.", code=error_codes.INVALID_TRANSACTION_TYPE)
    return _TYPE_ALIASES[key]


def _category_index(user) -> dict[tuple[str, str], int]:
    index: dict[tuple[str, str], int] = {}
    for cid, kind, name in Category.objects.filter(user=user).values_list("id", "kind", "name"):
        index.setdefault((kind, name.strip().lower()), cid)
    return index


def decode_upload(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AppError("CSV must be UTF-8 encoded.", code=error_codes.IMPORT_BAD_ENCODING) from exc


def _parse_rows(raw: str) -> list[dict]:
    if not raw or not raw.strip():
        raise AppError("CSV is empty.", code=error_codes.IMPORT_EMPTY)
    if len(raw.encode("utf-8")) > settings.IMPORT_MAX_BYTES:
        raise AppError("CSV is too large.", code=error_codes.IMPORT_TOO_LARGE)
    reader = csv.DictReader(io.StringIO(raw))
    if not reader.fieldnames:
        raise AppError("CSV has no header row.", code=error_codes.IMPORT_MISSING_COLUMNS)
    reader.fieldnames = [(h or "").strip().lower() for h in reader.fieldnames]
    missing = [c for c in REQUIRED_COLUMNS if c not in reader.fieldnames]
    if missing:
        raise AppError(f"Missing columns: {', '.join(missing)}.", code=error_codes.IMPORT_MISSING_COLUMNS)
    rows = []
    for line_no, row in enumerate(reader, start=2):
        if len(rows) >= settings.IMPORT_MAX_ROWS:
            raise AppError(f"CSV exceeds {settings.IMPORT_MAX_ROWS} rows.", code=error_codes.IMPORT_TOO_LARGE)
        if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
            continue  # blank line
        rows.append({"line": line_no, **{k: (v or "").strip() if isinstance(v, str) else "" for k, v in row.items() if k}})
    if not rows:
        raise AppError("CSV has no data rows.", code=error_codes.IMPORT_EMPTY)
    return rows


def import_transactions_csv(
    *,
    user,
    account_id: int,
    raw: str,
    skip_duplicates: bool = True,
    auto_categorize: bool = False,
    dry_run: bool = False,
    category_overrides: dict[int, int | None] | None = None,
) -> dict:
    from apps.billing.services.subscriptions import require_feature

    require_feature(user, "import")
    account = AccountBook.objects.filter(id=account_id, user=user, is_archived=False).first()
    if account is None:
        raise ResourceNotFoundError(detail="Account not found.", code=error_codes.ACCOUNT_NOT_FOUND)
    rows = _parse_rows(raw)
    categories = _category_index(user)
    overrides = category_overrides or {}

    parsed, errors = [], []
    for row in rows:
        try:
            item = {
                "line": row["line"],
                "occurred_on": parse_date(row.get("date", "")),
                "amount": positive_money(normalize_amount(row.get("amount", ""))),
                "type": parse_type(row.get("type", "")),
                "title": row.get("title", "")[:200],
                "note": row.get("note", ""),
                "category_name": row.get("category", ""),
            }
        except (RowError, AppError) as exc:
            errors.append({"row": row["line"], "code": exc.code, "message": str(exc)})
            continue
        parsed.append(item)

    # Chronological posting so an early income can fund a later expense in the same file.
    parsed.sort(key=lambda r: (r["occurred_on"], r["line"]))
    created, duplicates, preview = 0, 0, []
    suggester = None
    if auto_categorize:
        from apps.agent_ui.services.categorizer import suggest_categories

        suggester = suggest_categories

    with transaction.atomic():
        for item in parsed:
            kind = "expense" if item["type"] == TransactionType.EXPENSE else "income"
            category_id, category_source, confidence = None, None, None
            if item["line"] in overrides:
                # The user's confirmed choice from the preview wins; ownership + kind are checked on create.
                category_id = overrides[item["line"]]
                category_source = "user" if category_id else None
            elif item["category_name"]:
                category_id = categories.get((kind, item["category_name"].lower()))
                if category_id is None:
                    errors.append(
                        {
                            "row": item["line"],
                            "code": error_codes.CATEGORY_NOT_FOUND,
                            "message": f"Unknown {kind} category {item['category_name']!r}; imported uncategorized.",
                        }
                    )
                else:
                    category_source = "csv"
            if category_id is None and item["line"] not in overrides and suggester and item["title"]:
                best = suggester(user=user, title=item["title"], txn_type=item["type"], limit=1)
                if best and best[0]["confidence"] >= 0.6:
                    category_id, category_source, confidence = best[0]["category_id"], "agent", best[0]["confidence"]
            row_out = {
                "row": item["line"],
                "type": item["type"],
                "amount": str(item["amount"]),
                "occurred_on": item["occurred_on"].isoformat(),
                "title": item["title"],
                "category_id": category_id,
                "category_source": category_source,
                "confidence": confidence,
                "duplicate": False,
            }
            if skip_duplicates and Transaction.objects.filter(
                user=user,
                account=account,
                type=item["type"],
                amount=item["amount"],
                occurred_on=item["occurred_on"],
                title=item["title"],
            ).exists():
                duplicates += 1
                if dry_run:
                    preview.append({**row_out, "duplicate": True})
                continue
            try:
                with transaction.atomic():
                    create_expense_income(
                        user=user,
                        txn_type=item["type"],
                        amount=item["amount"],
                        account_id=account.id,
                        occurred_on=item["occurred_on"],
                        category_id=category_id,
                        title=item["title"],
                        note=item["note"],
                    )
            except (AppError, CodedAPIException) as exc:
                errors.append({"row": item["line"], "code": exc.code, "message": str(getattr(exc, "detail", exc))})
                continue
            created += 1
            if dry_run:
                preview.append(row_out)
        if dry_run:
            transaction.set_rollback(True)

    errors.sort(key=lambda e: e["row"])
    preview.sort(key=lambda r: r["row"])
    result = {
        "created": created,
        "skipped_duplicates": duplicates,
        "errors": errors,
        "dry_run": dry_run,
        "rows": preview,
    }
    if not dry_run:
        log_event(
            audit_constants.IMPORTS_CSV_IMPORTED,
            user=user,
            metadata={
                "account_id": account.id,
                "created": created,
                "errors": len(errors),
                "duplicates": duplicates,
                "category_overrides": len(overrides),
            },
        )
    return result
