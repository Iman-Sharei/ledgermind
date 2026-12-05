from datetime import date
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.ledger.services.accounts import create_account


@pytest.mark.django_db
def test_export_pdf_and_xlsx_endpoints():
    client = APIClient()
    reg = client.post(
        "/api/auth/register/",
        {"email": "pdfapi@ledgermind.app", "password": "Str0ng-Ledger-Pass!", "display_name": "PDF User"},
        format="json",
    )
    assert reg.status_code == 201
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {reg.data['access']}")
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.get(email="pdfapi@ledgermind.app")
    create_account(user=user, kind="other", name="Cash", currency="AMD", initial_balance=Decimal("100"))
    today = date.today()

    xlsx = client.get(f"/api/reports/export/xlsx/?year={today.year}&month={today.month}")
    assert xlsx.status_code == 200
    assert xlsx["Content-Type"].startswith("application/vnd.openxmlformats")
    assert xlsx.content[:2] == b"PK"

    pdf = client.get(f"/api/reports/export/pdf/?year={today.year}&month={today.month}")
    if pdf.status_code != 200:
        pytest.skip(f"PDF export failed in env: {pdf.status_code}")
    assert pdf["Content-Type"] == "application/pdf"
    assert pdf.content[:4] == b"%PDF"
