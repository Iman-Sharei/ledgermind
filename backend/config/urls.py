from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.utils.api.health import HealthView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", HealthView.as_view(), name="health"),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger"),
    path("api/auth/", include("apps.authn.api.urls")),
    path("api/accounts/", include("apps.accounts.api.urls")),
    path("api/ledger/", include("apps.ledger.api.urls")),
    path("api/assets/", include("apps.assets.api.urls")),
    path("api/budget/", include("apps.budget.api.urls")),
    path("api/dues/", include("apps.dues.api.urls")),
    path("api/reports/", include("apps.reports.api.urls")),
    path("api/imports/", include("apps.imports.api.urls")),
    path("api/settings/", include("apps.settings_app.api.urls")),
    path("api/agent/", include("apps.agent_ui.api.urls")),
]
