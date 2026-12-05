import pytest
from rest_framework.test import APIClient


@pytest.mark.django_db
def test_register_login_me():
    client = APIClient()
    reg = client.post(
        "/api/auth/register/",
        {"email": "user@ledgermind.app", "password": "Str0ng-Ledger-Pass!", "display_name": "LedgerMind"},
        format="json",
    )
    assert reg.status_code == 201
    assert "access" in reg.data
    token = reg.data["access"]
    me = client.get("/api/accounts/me/", HTTP_AUTHORIZATION=f"Bearer {token}")
    assert me.status_code == 200
    assert me.data["email"] == "user@ledgermind.app"

    login = client.post(
        "/api/auth/login/",
        {"email": "user@ledgermind.app", "password": "Str0ng-Ledger-Pass!"},
        format="json",
    )
    assert login.status_code == 200
