from datetime import date, timedelta
from decimal import Decimal

import pytest

from apps.dues.services import parties as party_services
from apps.ledger.models import AccountBook, Transaction, TransactionType
from apps.ledger.services import transactions as txn_services
from apps.utils import error_codes
from apps.utils.exceptions import AppError, ResourceNotFoundError

TODAY = date.today()


def _bal(acc) -> Decimal:
    return AccountBook.objects.get(id=acc.id).balance


def _expense(api, account, amount="10", **extra):
    return api.post(
        "/api/ledger/transactions/",
        {"type": "expense", "amount": amount, "account_id": account.id, "occurred_on": TODAY.isoformat(), **extra},
        format="json",
    )


# ---------------------------------------------------------------- input validation


@pytest.mark.django_db
@pytest.mark.parametrize("amount", ["0", "-5", "0.001", "abc", "1e5000", "12.345"])
def test_api_rejects_bad_amounts_without_touching_balance(api, user, make_account, amount):
    acc = make_account(user, balance="100")
    resp = _expense(api, acc, amount)
    assert resp.status_code == 400
    assert _bal(acc) == Decimal("100.00")
    assert Transaction.objects.filter(type=TransactionType.EXPENSE).count() == 0


@pytest.mark.django_db
def test_service_rounds_sub_cent_amounts_consistently(user, make_account):
    acc = make_account(user, balance="10")
    txn = txn_services.create_expense_income(
        user=user, txn_type="expense", amount=Decimal("1.005"), account_id=acc.id, occurred_on=TODAY
    )
    assert txn.amount == Decimal("1.01")
    assert _bal(acc) == Decimal("8.99")


@pytest.mark.django_db
def test_negative_or_untracked_initial_balance_rejected(api):
    neg = api.post("/api/ledger/accounts/", {"kind": "other", "name": "X", "currency": "AMD", "initial_balance": "-5"}, format="json")
    assert neg.status_code == 400
    untracked = api.post(
        "/api/ledger/accounts/",
        {"kind": "other", "name": "X", "currency": "AMD", "initial_balance": "5", "track_balance": False},
        format="json",
    )
    assert untracked.status_code == 400
    assert untracked.json()["code"] == error_codes.INITIAL_BALANCE_REQUIRES_TRACKING
    assert not AccountBook.objects.exists()


@pytest.mark.django_db
def test_account_card_last4_must_be_four_digits(api):
    resp = api.post("/api/ledger/accounts/", {"kind": "bank_card", "name": "Card", "currency": "AMD", "card_number_last4": "12a4"}, format="json")
    assert resp.status_code == 400


@pytest.mark.django_db
@pytest.mark.parametrize("query", ["month=2026", "month=2026-13", "month=abc-de", "occurred_on=not-a-date", "type=bogus", "date_from=2026-02-01&date_to=2026-01-01", "account_id=-1"])
def test_transaction_list_bad_filters_are_400_not_500(api, query):
    assert api.get(f"/api/ledger/transactions/?{query}").status_code == 400


# ---------------------------------------------------------------- IDOR


@pytest.mark.django_db
def test_cannot_touch_another_users_ledger(api, user, other_user, make_account):
    theirs = make_account(other_user, name="Theirs", balance="500")
    their_txn = txn_services.create_expense_income(user=other_user, txn_type="expense", amount=Decimal("5"), account_id=theirs.id, occurred_on=TODAY)
    their_cat = other_user.categories.filter(kind="expense").first()
    their_party = party_services.create_party(user=other_user, name="Secret")
    mine = make_account(user, balance="100")

    assert api.get(f"/api/ledger/accounts/{theirs.id}/").status_code == 404
    assert api.patch(f"/api/ledger/accounts/{theirs.id}/", {"name": "pwn"}, format="json").status_code == 404
    assert api.delete(f"/api/ledger/accounts/{theirs.id}/").status_code == 404
    assert api.get(f"/api/ledger/transactions/{their_txn.id}/").status_code == 404
    assert api.patch(f"/api/ledger/transactions/{their_txn.id}/", {"amount": "1"}, format="json").status_code == 404
    assert api.delete(f"/api/ledger/transactions/{their_txn.id}/").status_code == 404
    assert _expense(api, theirs).status_code == 404
    assert _expense(api, mine, category_id=their_cat.id).status_code == 404
    assert _expense(api, mine, party_id=their_party.id).status_code == 404
    assert api.patch(f"/api/ledger/categories/{their_cat.id}/", {"name": "pwn"}, format="json").status_code == 404
    assert api.delete(f"/api/ledger/categories/{their_cat.id}/").status_code == 404
    transfer = api.post(
        "/api/ledger/transfers/",
        {"amount": "1", "from_account_id": theirs.id, "to_account_id": mine.id, "occurred_on": TODAY.isoformat()},
        format="json",
    )
    assert transfer.status_code == 404
    assert _bal(theirs) == Decimal("495.00")
    assert api.get(f"/api/ledger/transactions/?account_id={theirs.id}").json()["count"] == 0


# ---------------------------------------------------------------- update in place


@pytest.mark.django_db
def test_update_keeps_identity_links_and_party(user, make_account):
    acc = make_account(user, balance="1000")
    party = party_services.create_party(user=user, name="Ani")
    txn = txn_services.create_expense_income(
        user=user, txn_type="expense", amount=Decimal("100"), account_id=acc.id, occurred_on=TODAY,
        party_id=party.id, source_type="cheque", source_id=42,
    )
    created_at = txn.created_at
    updated = txn_services.update_expense_income(user=user, txn_id=txn.id, amount=Decimal("150"), title="edited")
    assert updated.id == txn.id
    assert updated.created_at == created_at
    assert (updated.party_id, updated.source_type, updated.source_id) == (party.id, "cheque", 42)
    assert _bal(acc) == Decimal("850.00")


@pytest.mark.django_db
def test_update_null_category_clears_it_and_omitted_keeps_it(api, user, make_account, category):
    acc = make_account(user, balance="100")
    cafe = category("Café")
    txn = _expense(api, acc, category_id=cafe.id).json()
    kept = api.patch(f"/api/ledger/transactions/{txn['id']}/", {"title": "x"}, format="json").json()
    assert kept["category"] == cafe.id
    cleared = api.patch(f"/api/ledger/transactions/{txn['id']}/", {"category_id": None}, format="json").json()
    assert cleared["category"] is None


@pytest.mark.django_db
def test_update_moving_to_poorer_account_rolls_back(user, make_account):
    rich = make_account(user, name="Rich", balance="1000")
    poor = make_account(user, name="Poor", balance="10")
    txn = txn_services.create_expense_income(user=user, txn_type="expense", amount=Decimal("500"), account_id=rich.id, occurred_on=TODAY)
    with pytest.raises(AppError) as exc:
        txn_services.update_expense_income(user=user, txn_id=txn.id, account_id=poor.id)
    assert exc.value.code == error_codes.INSUFFICIENT_BALANCE
    assert (_bal(rich), _bal(poor)) == (Decimal("500.00"), Decimal("10.00"))
    assert Transaction.objects.get(id=txn.id).account_id == rich.id


@pytest.mark.django_db
def test_update_can_reuse_its_own_reversed_amount(user, make_account):
    acc = make_account(user, balance="100")
    txn = txn_services.create_expense_income(user=user, txn_type="expense", amount=Decimal("100"), account_id=acc.id, occurred_on=TODAY)
    assert _bal(acc) == Decimal("0.00")
    txn_services.update_expense_income(user=user, txn_id=txn.id, amount=Decimal("90"))
    assert _bal(acc) == Decimal("10.00")


@pytest.mark.django_db
def test_linked_txn_cannot_change_currency(user, make_account):
    amd = make_account(user, name="AMD", balance="1000")
    eur = make_account(user, name="EUR", currency="EUR", balance="1000")
    txn = txn_services.create_expense_income(
        user=user, txn_type="expense", amount=Decimal("10"), account_id=amd.id, occurred_on=TODAY, source_type="installment", source_id=1
    )
    with pytest.raises(AppError) as exc:
        txn_services.update_expense_income(user=user, txn_id=txn.id, account_id=eur.id)
    assert exc.value.code == error_codes.CURRENCY_MISMATCH


@pytest.mark.django_db
def test_transfer_and_party_transfer_are_not_editable(api, user, make_account):
    a = make_account(user, name="A", balance="100")
    b = make_account(user, name="B")
    t = txn_services.create_transfer(user=user, amount=Decimal("10"), from_account_id=a.id, to_account_id=b.id, occurred_on=TODAY)
    resp = api.patch(f"/api/ledger/transactions/{t.id}/", {"amount": "1"}, format="json")
    assert resp.status_code == 400
    assert resp.json()["code"] == error_codes.TRANSACTION_NOT_EDITABLE


@pytest.mark.django_db
def test_category_kind_must_match(api, user, make_account, category):
    acc = make_account(user, balance="100")
    resp = _expense(api, acc, category_id=category("Salary", "income").id)
    assert resp.status_code == 400
    assert resp.json()["code"] == error_codes.CATEGORY_KIND_MISMATCH


# ---------------------------------------------------------------- archived / untracked


@pytest.mark.django_db
def test_archived_account_blocks_new_money_but_old_txn_can_be_deleted(api, user, make_account):
    acc = make_account(user, balance="100")
    txn = txn_services.create_expense_income(user=user, txn_type="expense", amount=Decimal("40"), account_id=acc.id, occurred_on=TODAY)
    assert api.delete(f"/api/ledger/accounts/{acc.id}/").status_code == 200
    assert _expense(api, acc).status_code == 404
    assert api.delete(f"/api/ledger/transactions/{txn.id}/").status_code == 204
    assert _bal(acc) == Decimal("100.00")
    restored = api.patch(f"/api/ledger/accounts/{acc.id}/", {"is_archived": False}, format="json")
    assert restored.status_code == 200 and restored.json()["is_archived"] is False


@pytest.mark.django_db
def test_untracked_account_never_moves_and_is_excluded_from_totals(api, user, make_account):
    tracked = make_account(user, name="T", balance="100")
    untracked = make_account(user, name="U", track_balance=False)
    _expense(api, untracked, "999999")
    assert _bal(untracked) == Decimal("0.00")
    txn = Transaction.objects.get(account=untracked, type="expense")
    api.delete(f"/api/ledger/transactions/{txn.id}/")
    assert _bal(untracked) == Decimal("0.00")
    home = api.get("/api/ledger/home/").json()
    assert home["balances_by_currency"] == {"AMD": "100.00"}
    assert {a["id"] for a in home["accounts"]} == {tracked.id, untracked.id}


@pytest.mark.django_db
def test_home_hero_currency_is_never_just_the_first_key(api, user, make_account):
    make_account(user, name="A euro card", currency="EUR", balance="200")  # sorts first
    make_account(user, name="Main", currency="AMD", balance="500000")
    home = api.get("/api/ledger/home/").json()
    assert list(home["balances_by_currency"]) == ["AMD", "EUR"]
    assert home["primary_currency"] == "AMD"  # the user's display currency, held
    user.display_currency = "GBP"
    user.save(update_fields=["display_currency"])
    make_account(user, name="Savings", currency="EUR", balance="50")
    assert api.get("/api/ledger/home/").json()["primary_currency"] == "EUR"  # not held → most-used currency


# ---------------------------------------------------------------- transfers


@pytest.mark.django_db
def test_transfer_guards(user, make_account):
    a = make_account(user, name="A", balance="100")
    b = make_account(user, name="B")
    eur = make_account(user, name="E", currency="EUR")
    with pytest.raises(AppError) as same:
        txn_services.create_transfer(user=user, amount=Decimal("1"), from_account_id=a.id, to_account_id=a.id, occurred_on=TODAY)
    assert same.value.code == error_codes.SAME_ACCOUNT_TRANSFER
    with pytest.raises(AppError) as ccy:  # cross-currency needs a rate: none given and none stored
        txn_services.create_transfer(user=user, amount=Decimal("1"), from_account_id=a.id, to_account_id=eur.id, occurred_on=TODAY)
    assert ccy.value.code == error_codes.FX_RATE_REQUIRED
    with pytest.raises(AppError) as mismatch:
        txn_services.create_transfer(user=user, amount=Decimal("1"), from_account_id=a.id, to_account_id=b.id, occurred_on=TODAY, to_amount=Decimal("2"))
    assert mismatch.value.code == error_codes.TRANSFER_AMOUNT_MISMATCH
    with pytest.raises(AppError) as poor:
        txn_services.create_transfer(user=user, amount=Decimal("101"), from_account_id=a.id, to_account_id=b.id, occurred_on=TODAY)
    assert poor.value.code == error_codes.INSUFFICIENT_BALANCE
    with pytest.raises(ResourceNotFoundError):
        txn_services.create_transfer(user=user, amount=Decimal("1"), from_account_id=a.id, to_account_id=999999, occurred_on=TODAY)
    assert (_bal(a), _bal(b)) == (Decimal("100.00"), Decimal("0.00"))


@pytest.mark.django_db
def test_delete_transfer_reverses_both_sides(user, make_account):
    a = make_account(user, name="A", balance="100")
    b = make_account(user, name="B")
    t = txn_services.create_transfer(user=user, amount=Decimal("30"), from_account_id=a.id, to_account_id=b.id, occurred_on=TODAY)
    txn_services.delete_transaction(user=user, txn_id=t.id)
    assert (_bal(a), _bal(b)) == (Decimal("100.00"), Decimal("0.00"))


# ---------------------------------------------------------------- party transfers


@pytest.mark.django_db
def test_settled_party_adopts_currency_of_next_movement(user, make_account):
    eur = make_account(user, name="EUR", currency="EUR", balance="100")
    party = party_services.create_party(user=user, name="Ani", currency="AMD")
    txn_services.create_party_transfer(user=user, amount=Decimal("10"), account_id=eur.id, party_id=party.id, direction="pay", occurred_on=TODAY)
    party.refresh_from_db()
    assert (party.currency, party.balance) == ("EUR", Decimal("10.00"))


@pytest.mark.django_db
def test_party_with_open_balance_rejects_other_currency(user, make_account):
    amd = make_account(user, name="AMD", balance="100")
    eur = make_account(user, name="EUR", currency="EUR", balance="100")
    party = party_services.create_party(user=user, name="Ani")
    txn_services.create_party_transfer(user=user, amount=Decimal("10"), account_id=amd.id, party_id=party.id, direction="pay", occurred_on=TODAY)
    with pytest.raises(AppError) as exc:
        txn_services.create_party_transfer(user=user, amount=Decimal("5"), account_id=eur.id, party_id=party.id, direction="receive", occurred_on=TODAY)
    assert exc.value.code == error_codes.CURRENCY_MISMATCH
    assert _bal(eur) == Decimal("100.00")


@pytest.mark.django_db
def test_deleting_party_transfer_restores_party_and_account(user, make_account):
    acc = make_account(user, balance="100")
    party = party_services.create_party(user=user, name="Ani")
    t = txn_services.create_party_transfer(user=user, amount=Decimal("25"), account_id=acc.id, party_id=party.id, direction="receive", occurred_on=TODAY)
    assert _bal(acc) == Decimal("125.00")
    txn_services.delete_transaction(user=user, txn_id=t.id)
    party.refresh_from_db()
    assert (_bal(acc), party.balance) == (Decimal("100.00"), Decimal("0.00"))


# ---------------------------------------------------------------- categories & queries


@pytest.mark.django_db
def test_category_duplicates_conflict_case_insensitively(api):
    first = api.post("/api/ledger/categories/", {"kind": "expense", "name": "Pets"}, format="json")
    assert first.status_code == 201
    dup = api.post("/api/ledger/categories/", {"kind": "expense", "name": "pets"}, format="json")
    assert dup.status_code == 409 and dup.json()["code"] == error_codes.CATEGORY_EXISTS
    # same name under a different kind is fine
    assert api.post("/api/ledger/categories/", {"kind": "income", "name": "Pets"}, format="json").status_code == 201
    child = api.post("/api/ledger/categories/", {"kind": "expense", "name": "Vet", "parent_id": first.json()["id"]}, format="json")
    assert child.status_code == 201
    grandchild = api.post("/api/ledger/categories/", {"kind": "expense", "name": "X", "parent_id": child.json()["id"]}, format="json")
    assert grandchild.status_code == 400 and grandchild.json()["code"] == error_codes.CATEGORY_DEPTH_EXCEEDED
    rename = api.patch(f"/api/ledger/categories/{child.json()['id']}/", {"name": "Groceries"}, format="json")
    assert rename.status_code == 200  # Groceries exists under Food, not under Pets


@pytest.mark.django_db
def test_category_delete_uncategorizes_transactions(api, user, make_account, category):
    acc = make_account(user, balance="100")
    cafe = category("Café")
    txn = _expense(api, acc, category_id=cafe.id).json()
    assert api.delete(f"/api/ledger/categories/{cafe.id}/").status_code == 204
    assert Transaction.objects.get(id=txn["id"]).category_id is None
    assert _bal(acc) == Decimal("90.00")


@pytest.mark.django_db
def test_seed_is_idempotent(api, user):
    count = user.categories.count()
    resp = api.post("/api/ledger/categories/seed/")
    assert resp.json() == {"status": "exists", "created": False}
    assert user.categories.count() == count


@pytest.mark.django_db
def test_transaction_filters(api, user, make_account, category):
    a = make_account(user, name="A", balance="1000")
    b = make_account(user, name="B")
    food = category("Food & Dining")
    cafe = category("Café")
    _expense(api, a, "10", category_id=cafe.id, title="latte")
    api.post(
        "/api/ledger/transactions/",
        {"type": "expense", "amount": "5", "account_id": a.id, "occurred_on": (TODAY - timedelta(days=40)).isoformat(), "title": "old"},
        format="json",
    )
    txn_services.create_transfer(user=user, amount=Decimal("1"), from_account_id=a.id, to_account_id=b.id, occurred_on=TODAY)
    assert api.get(f"/api/ledger/transactions/?category_id={food.id}").json()["count"] == 1  # child rolled up
    assert api.get(f"/api/ledger/transactions/?account_id={b.id}").json()["count"] == 1  # transfer in
    assert api.get("/api/ledger/transactions/?q=LATTE").json()["count"] == 1
    assert api.get(f"/api/ledger/transactions/?month={TODAY:%Y-%m}&type=expense").json()["count"] == 1
    window = api.get(f"/api/ledger/transactions/?date_from={(TODAY - timedelta(days=41)).isoformat()}&date_to={(TODAY - timedelta(days=39)).isoformat()}")
    assert window.json()["count"] == 1
    row = api.get("/api/ledger/transactions/?q=latte").json()["results"][0]
    assert row["category_name"] == "Café" and row["account_name"] == "A"


@pytest.mark.django_db
def test_create_account_service_rejects_unknown_kind_or_currency(user):
    from apps.ledger.models import AccountBook
    from apps.ledger.services.accounts import create_account
    from apps.utils import error_codes
    from apps.utils.exceptions import AppError

    for kind, currency in (("bank", "AMD"), ("other", "XYZ")):
        with pytest.raises(AppError) as exc:
            create_account(user=user, kind=kind, name="Bad", currency=currency)
        assert exc.value.code == error_codes.VALIDATION_ERROR
    assert not AccountBook.objects.filter(user=user, name="Bad").exists()
