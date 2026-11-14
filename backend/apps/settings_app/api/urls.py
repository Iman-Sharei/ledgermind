from django.urls import path

from apps.settings_app.api.views import BackupExportView, PinSetView, PinVerifyView, SettingsView

urlpatterns = [
    path("", SettingsView.as_view(), name="settings"),
    path("pin/", PinSetView.as_view(), name="settings-pin"),
    path("pin/verify/", PinVerifyView.as_view(), name="settings-pin-verify"),
    path("backup/", BackupExportView.as_view(), name="settings-backup"),
]
