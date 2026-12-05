from django.urls import path

from apps.authn.api import views as v

urlpatterns = [
    path("register/", v.RegisterView.as_view(), name="auth-register"),
    path("login/", v.LoginView.as_view(), name="auth-login"),
    path("login/2fa/", v.MfaLoginView.as_view(), name="auth-login-2fa"),
    path("refresh/", v.RefreshView.as_view(), name="auth-refresh"),
    path("logout/", v.LogoutView.as_view(), name="auth-logout"),
    path("password/change/", v.PasswordChangeView.as_view(), name="auth-password-change"),
    path("password/reset/", v.PasswordResetRequestView.as_view(), name="auth-password-reset"),
    path("password/reset/confirm/", v.PasswordResetConfirmView.as_view(), name="auth-password-reset-confirm"),
    path("2fa/", v.MfaStatusView.as_view(), name="auth-2fa"),
    path("2fa/setup/", v.MfaSetupView.as_view(), name="auth-2fa-setup"),
    path("2fa/confirm/", v.MfaConfirmView.as_view(), name="auth-2fa-confirm"),
    path("2fa/disable/", v.MfaDisableView.as_view(), name="auth-2fa-disable"),
    path("email/verify/", v.EmailVerifyView.as_view(), name="auth-email-verify"),
    path("email/verify/resend/", v.EmailVerifyResendView.as_view(), name="auth-email-verify-resend"),
    path("email/change/", v.EmailChangeView.as_view(), name="auth-email-change"),
    path("email/change/confirm/", v.EmailChangeConfirmView.as_view(), name="auth-email-change-confirm"),
    path("sessions/", v.SessionListView.as_view(), name="auth-sessions"),
    path("sessions/revoke-others/", v.SessionRevokeOthersView.as_view(), name="auth-sessions-revoke-others"),
    path("sessions/<uuid:session_id>/", v.SessionDetailView.as_view(), name="auth-session-detail"),
]
