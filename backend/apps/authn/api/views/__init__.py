"""Auth endpoints, split by resource: session (sign in/out, tokens), account (password, devices), mfa, email."""

from apps.authn.api.views.account import (
    PasswordChangeView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    SessionDetailView,
    SessionListView,
    SessionRevokeOthersView,
)
from apps.authn.api.views.email import EmailChangeConfirmView, EmailChangeView, EmailVerifyResendView, EmailVerifyView
from apps.authn.api.views.mfa import MfaConfirmView, MfaDisableView, MfaSetupView, MfaStatusView
from apps.authn.api.views.session import LoginView, LogoutView, MfaLoginView, RefreshView, RegisterView

__all__ = [
    "EmailChangeConfirmView",
    "EmailChangeView",
    "EmailVerifyResendView",
    "EmailVerifyView",
    "LoginView",
    "LogoutView",
    "MfaConfirmView",
    "MfaDisableView",
    "MfaLoginView",
    "MfaSetupView",
    "MfaStatusView",
    "PasswordChangeView",
    "PasswordResetConfirmView",
    "PasswordResetRequestView",
    "RefreshView",
    "RegisterView",
    "SessionDetailView",
    "SessionListView",
    "SessionRevokeOthersView",
]
