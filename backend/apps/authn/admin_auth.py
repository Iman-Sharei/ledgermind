"""Admin sign-in (ADR 0004): the same per-address lock as the API, plus a TOTP code for staff."""

from __future__ import annotations

from django import forms
from django.conf import settings
from django.contrib.admin.forms import AdminAuthenticationForm

from apps.authn.services import lockout, mfa
from apps.utils.exceptions import RateLimitError


class AdminOTPAuthenticationForm(AdminAuthenticationForm):
    otp_code = forms.CharField(label="Authenticator code", required=False, max_length=32, widget=forms.TextInput(attrs={"autocomplete": "one-time-code"}))

    def clean(self):
        subject = lockout.subject_key(self.data.get("username", ""))
        try:
            lockout.ensure_not_locked(subject)
        except RateLimitError as exc:
            raise forms.ValidationError("Too many failed attempts. Try again later.", code="locked") from exc
        try:
            cleaned = super().clean()
        except forms.ValidationError:
            lockout.register_failure(subject, scope="admin")
            raise
        if settings.ADMIN_REQUIRE_2FA:
            user = self.get_user()
            if not mfa.is_enabled(user):
                raise forms.ValidationError("Two-step sign-in is required: run `manage.py totp_setup <email>` first.", code="mfa_setup")
            if mfa.verify_user_code(user=user, code=self.cleaned_data.get("otp_code", "")) is None:
                lockout.register_failure(subject, scope="admin")
                raise forms.ValidationError("That authenticator code is not valid.", code="mfa_invalid")
        lockout.clear_failures(subject)
        return cleaned
