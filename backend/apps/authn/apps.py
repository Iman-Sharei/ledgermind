from django.apps import AppConfig


class AuthnConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.authn"
    label = "authn"

    def ready(self):
        from django.contrib import admin

        from apps.authn import schema  # noqa: F401  (registers the OpenAPI auth extension)
        from apps.authn.admin_auth import AdminOTPAuthenticationForm

        admin.site.login_form = AdminOTPAuthenticationForm
        admin.site.login_template = "authn/admin_login.html"
