import pytest

from apps.billing.tests.test_billing import SECRET


@pytest.fixture
def billing_on(settings):
    settings.BILLING_ENABLED = True
    settings.BILLING_PROVIDER = "generic"
    settings.BILLING_WEBHOOK_SECRET = SECRET
    settings.BILLING_CHECKOUT_URL = "https://pay.example/plus?ref={user_id}&email={email}"
    settings.PLUS_FEATURES = ["export", "import", "agent", "cloud_backup"]
    return settings
