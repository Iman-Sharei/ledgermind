from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.ledger.models import AccountBook, Transaction
from apps.ledger.services.transactions import create_expense_income
from apps.utils import error_codes


def _post(api, account, csv_text, **extra):
    return api.post("/api/imports/csv/", {"account_id": account.id, "csv_text": csv_text, **extra}, format="json")


@pytest.mark.django_db
def test_happy_path_with_persian_digits_separators_and_categories(api, user, make_account):
    acc = make_account(user, balance="0")
    csv_text = (
        "Date,Amount,Type,Title,Category\n"
        "2026-01-05,۱۲۰٬۰۰۰,income,Salary Jan,Salary\n"
        "2026/01/06,\"15,000\",expense,Coffee,Café\n"
        "\n"
        "2026-01-07,2 500.50,خرج,Taxi ride,\n"
    )
    body = _post(api, acc, csv_text).json()
    assert body["created"] == 3 and body["errors"] == []
    assert AccountBook.objects.get(id=acc.id).balance == Decimal("102499.50")
    coffee = Transaction.objects.get(title="Coffee")
    assert coffee.category.name == "Café"


@pytest.mark.django_db
def test_rows_are_posted_chronologically(api, user, make_account):
    acc = make_account(user, balance="0")
    # expense listed first but dated after the income that funds it
    body = _post(api, acc, "date,amount,type\n2026-02-02,50,expense\n2026-02-01,100,income\n").json()
    assert body["created"] == 2 and body["errors"] == []


@pytest.mark.django_db
def test_row_errors_are_reported_with_codes(api, user, make_account):
    acc = make_account(user, balance="10")
    csv_text = (
        "date,amount,type,category\n"
        "2026-13-01,5,expense,\n"
        "2026-01-01,abc,expense,\n"
        "2026-01-01,5,transfer,\n"
        "2026-01-01,500,expense,\n"
        "2026-01-01,1,expense,NoSuchCategory\n"
    )
    body = _post(api, acc, csv_text).json()
    codes = {e["row"]: e["code"] for e in body["errors"]}
    assert codes[2] == error_codes.VALIDATION_ERROR
    assert codes[3] == error_codes.INVALID_AMOUNT
    assert codes[4] == error_codes.INVALID_TRANSACTION_TYPE
    assert codes[5] == error_codes.INSUFFICIENT_BALANCE
    assert codes[6] == error_codes.CATEGORY_NOT_FOUND
    assert body["created"] == 1  # the uncategorized fallback for row 6


@pytest.mark.django_db
def test_duplicates_skipped_and_dry_run_writes_nothing(api, user, make_account):
    acc = make_account(user, balance="100")
    csv_text = "date,amount,type,title\n2026-01-01,10,expense,Lunch\n"
    preview = _post(api, acc, csv_text, dry_run=True).json()
    assert preview["dry_run"] is True and preview["created"] == 1 and len(preview["rows"]) == 1
    assert not Transaction.objects.filter(title="Lunch").exists()
    assert AccountBook.objects.get(id=acc.id).balance == Decimal("100.00")
    assert _post(api, acc, csv_text).json()["created"] == 1
    again = _post(api, acc, csv_text).json()
    assert (again["created"], again["skipped_duplicates"]) == (0, 1)


@pytest.mark.django_db
def test_auto_categorize_from_history(api, user, make_account, category):
    acc = make_account(user, balance="1000")
    create_expense_income(user=user, txn_type="expense", amount=Decimal("3"), account_id=acc.id, occurred_on="2026-01-01", title="Yandex Go", category_id=category("Taxi").id)
    _post(api, acc, "date,amount,type,title\n2026-01-03,4,expense,Yandex Go\n", auto_categorize=True)
    assert Transaction.objects.filter(title="Yandex Go", category__name="Taxi").count() == 2


@pytest.mark.django_db
def test_structural_failures(api, user, other_user, make_account, settings):
    acc = make_account(user)
    theirs = make_account(other_user)
    assert _post(api, acc, "date,amount\n2026-01-01,5\n").json()["code"] == error_codes.IMPORT_MISSING_COLUMNS
    assert _post(api, acc, "date,amount,type\n").json()["code"] == error_codes.IMPORT_EMPTY
    assert _post(api, theirs, "date,amount,type\n2026-01-01,5,income\n").status_code == 404
    assert api.post("/api/imports/csv/", {"csv_text": "x"}, format="json").status_code == 400
    assert api.post("/api/imports/csv/", {"account_id": acc.id}, format="json").status_code == 400
    settings.IMPORT_MAX_ROWS = 2
    too_many = _post(api, acc, "date,amount,type\n" + "2026-01-01,1,income\n" * 3)
    assert too_many.json()["code"] == error_codes.IMPORT_TOO_LARGE
    assert not Transaction.objects.filter(account=acc, type="income").exists()


@pytest.mark.django_db
def test_file_upload_encoding_and_size(api, user, make_account, settings):
    acc = make_account(user)
    good = SimpleUploadedFile("t.csv", "﻿date,amount,type\n2026-01-01,5,income\n".encode(), content_type="text/csv")
    assert api.post("/api/imports/csv/", {"account_id": acc.id, "file": good}, format="multipart").json()["created"] == 1
    latin = SimpleUploadedFile("t.csv", "date,amount,type,title\n2026-01-01,5,income,caf\xe9\n".encode("latin-1"), content_type="text/csv")
    bad = api.post("/api/imports/csv/", {"account_id": acc.id, "file": latin}, format="multipart")
    assert bad.status_code == 400 and bad.json()["code"] == error_codes.IMPORT_BAD_ENCODING
    settings.IMPORT_MAX_BYTES = 10
    big = SimpleUploadedFile("t.csv", b"date,amount,type\n2026-01-01,5,income\n", content_type="text/csv")
    assert api.post("/api/imports/csv/", {"account_id": acc.id, "file": big}, format="multipart").json()["code"] == error_codes.IMPORT_TOO_LARGE


@pytest.mark.django_db
def test_preview_then_import_with_confirmed_categories(api, user, make_account, category):
    acc = make_account(user, balance="1000")
    taxi, groceries, cafe, restaurants = (category(n) for n in ("Taxi", "Groceries", "Café", "Restaurants"))
    create_expense_income(user=user, txn_type="expense", amount=Decimal("3"), account_id=acc.id, occurred_on="2026-01-01", title="Yandex Go", category_id=taxi.id)
    create_expense_income(user=user, txn_type="expense", amount=Decimal("10"), account_id=acc.id, occurred_on="2026-01-02", title="Lunch")
    csv_text = (
        "date,amount,type,title,category\n"
        "2026-01-03,4,expense,Yandex Go,\n"
        "2026-01-02,10,expense,Lunch,\n"
        "2026-01-04,7,expense,Snack,Café\n"
        "2026-01-05,9,expense,Mystery,\n"
    )
    before = Transaction.objects.count()
    preview = _post(api, acc, csv_text, dry_run=True, auto_categorize=True).json()
    assert Transaction.objects.count() == before
    rows = {r["row"]: r for r in preview["rows"]}
    assert [r["row"] for r in preview["rows"]] == [2, 3, 4, 5]  # file order, duplicates included
    assert (rows[2]["category_id"], rows[2]["category_source"], rows[2]["duplicate"]) == (taxi.id, "agent", False)
    assert rows[2]["confidence"] >= 0.6
    assert rows[3]["duplicate"] is True and preview["skipped_duplicates"] == 1 and preview["created"] == 3
    assert (rows[4]["category_id"], rows[4]["category_source"], rows[4]["confidence"]) == (cafe.id, "csv", None)
    assert rows[5]["category_id"] is None

    # The user changes the suggestion, clears the file's category and fills the empty one.
    overrides = {"2": groceries.id, "4": None, "5": restaurants.id}
    body = _post(api, acc, csv_text, category_overrides=overrides).json()
    assert (body["created"], body["skipped_duplicates"], body["errors"], body["rows"]) == (3, 1, [], [])
    got = dict(Transaction.objects.filter(account=acc, type="expense", occurred_on__gte="2026-01-03").values_list("title", "category_id"))
    assert got == {"Yandex Go": groceries.id, "Snack": None, "Mystery": restaurants.id}


@pytest.mark.django_db
def test_category_overrides_are_validated(api, user, other_user, make_account, category):
    acc = make_account(user, balance="100")
    theirs = category("Taxi", owner=other_user)
    salary = category("Salary", kind="income")
    csv_text = "date,amount,type,title\n2026-01-01,5,expense,A\n2026-01-01,6,expense,B\n2026-01-01,7,expense,C\n"
    body = _post(api, acc, csv_text, category_overrides={"2": theirs.id, "3": salary.id}).json()
    codes = {e["row"]: e["code"] for e in body["errors"]}
    assert codes == {2: error_codes.CATEGORY_NOT_FOUND, 3: error_codes.CATEGORY_KIND_MISMATCH}
    assert body["created"] == 1 and list(Transaction.objects.filter(account=acc, title__in="ABC").values_list("title", flat=True)) == ["C"]
    assert not Transaction.objects.filter(category=theirs).exists()
    bad = _post(api, acc, csv_text, category_overrides={"first": 1})
    assert bad.status_code == 400
    assert _post(api, acc, csv_text, category_overrides={"2": 0}).status_code == 400
