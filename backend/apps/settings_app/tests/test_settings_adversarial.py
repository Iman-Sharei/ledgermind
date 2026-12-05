import pytest

from apps.settings_app.models import UserSettings
from apps.utils import error_codes


@pytest.mark.django_db
def test_settings_validation(api):
    assert api.patch("/api/settings/", {"theme": "neon"}, format="json").status_code == 400
    lock = api.patch("/api/settings/", {"lock_enabled": True}, format="json")
    assert lock.status_code == 400 and lock.json()["code"] == error_codes.PIN_REQUIRED_FOR_LOCK
    ok = api.patch("/api/settings/", {"theme": "dark", "remind_cheques": False, "pin_hash": "x"}, format="json").json()
    assert ok["theme"] == "dark" and ok["remind_cheques"] is False and "pin_hash" not in ok


@pytest.mark.django_db
def test_pin_lockout_blocks_even_the_right_pin(api, settings):
    settings.PIN_MAX_FAILED_ATTEMPTS = 3
    api.post("/api/settings/pin/", {"pin": "2468"}, format="json")
    for _ in range(3):
        wrong = api.post("/api/settings/pin/verify/", {"pin": "1111"}, format="json")
        assert wrong.status_code == 403 and wrong.json()["code"] == error_codes.PIN_INVALID
    locked = api.post("/api/settings/pin/verify/", {"pin": "2468"}, format="json")
    assert locked.status_code == 429 and locked.json()["code"] == error_codes.PIN_LOCKED


@pytest.mark.django_db
def test_successful_pin_resets_failure_counter(api, settings):
    settings.PIN_MAX_FAILED_ATTEMPTS = 3
    api.post("/api/settings/pin/", {"pin": "2468"}, format="json")
    for _ in range(2):
        api.post("/api/settings/pin/verify/", {"pin": "0000"}, format="json")
    assert api.post("/api/settings/pin/verify/", {"pin": "2468"}, format="json").status_code == 200
    for _ in range(2):
        api.post("/api/settings/pin/verify/", {"pin": "0000"}, format="json")
    assert api.post("/api/settings/pin/verify/", {"pin": "2468"}, format="json").status_code == 200


@pytest.mark.django_db
def test_pin_change_and_removal_require_current_pin(api, user):
    assert api.post("/api/settings/pin/", {"pin": "12ab"}, format="json").json()["code"] == error_codes.PIN_NOT_NUMERIC
    assert api.post("/api/settings/pin/verify/", {"pin": "1234"}, format="json").json()["code"] == error_codes.PIN_NOT_SET
    api.post("/api/settings/pin/", {"pin": "1234"}, format="json")
    assert api.post("/api/settings/pin/", {"pin": "5678"}, format="json").status_code == 403
    assert api.post("/api/settings/pin/", {"pin": "5678", "current_pin": "1234"}, format="json").status_code == 200
    assert api.delete("/api/settings/pin/", {"current_pin": "1234"}, format="json").status_code == 403
    removed = api.delete("/api/settings/pin/", {"current_pin": "5678"}, format="json").json()
    assert removed == {"ok": True, "pin_set": False, "lock_enabled": False}
    prefs = UserSettings.objects.get(user=user)
    assert prefs.pin_hash == "" and prefs.lock_enabled is False


@pytest.mark.django_db
def test_backup_is_complete_scoped_and_secret_free(api, user, other_user, make_account):
    from apps.dues.services.parties import create_party

    make_account(user, name="Mine", balance="10")
    make_account(other_user, name="NotMine", balance="99")
    create_party(user=user, name="Ani")
    api.post("/api/settings/pin/", {"pin": "1234"}, format="json")
    body = api.get("/api/settings/backup/").json()
    for key in ("accounts", "transactions", "categories", "parties", "cheques", "installments", "notes", "reminders", "assets", "asset_transactions", "budgets", "settings"):
        assert key in body
    assert [a["name"] for a in body["accounts"]] == ["Mine"]
    assert "pin_hash" not in str(body) and "pbkdf2" not in str(body) and "md5$" not in str(body)
