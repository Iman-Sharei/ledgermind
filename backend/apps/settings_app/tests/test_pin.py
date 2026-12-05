import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

User = get_user_model()


@pytest.fixture
def client_user(db):
    c = APIClient()
    res = c.post(
        "/api/auth/register/",
        {"email": "pin@ledgermind.app", "password": "Str0ng-Ledger-Pass!", "display_name": "Pin"},
        format="json",
    )
    assert res.status_code == 201
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
    return c


@pytest.mark.django_db
def test_pin_set_and_verify(client_user):
    c = client_user
    r = c.post("/api/settings/pin/", {"pin": "1234"}, format="json")
    assert r.status_code == 200
    r = c.post("/api/settings/pin/verify/", {"pin": "1234"}, format="json")
    assert r.status_code == 200
    assert r.data["ok"] is True
    r = c.post("/api/settings/pin/verify/", {"pin": "9999"}, format="json")
    assert r.status_code >= 400


@pytest.mark.django_db
def test_backup_export(client_user):
    r = client_user.get("/api/settings/backup/")
    assert r.status_code == 200
    assert r.data["version"] == 2
    assert "accounts" in r.data
