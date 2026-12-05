"""
Personal data export (ADR 0007): everything LedgerMind holds about the signed-in user, as one JSON file.

- `data`: the restorable snapshot (same as the backup, so it can also be imported back);
- `profile`, `security` (sessions, biometric devices, push devices, two-step status), `subscription`;
- `assistant`: suggestions, feedback, category corrections, run metering, memory texts, spend profile;
- `audit_log`: the user's own audit trail (what was done on the account, when).

Never included: password / PIN hashes, TOTP secret and recovery codes, token ids, WebAuthn public keys and
credential ids, push endpoints / keys, embeddings. The password is asked again before export (step-up), the
call is throttled like sign-in, and the export itself is audited.
"""

from __future__ import annotations

from actlog import log_event
from django.utils import timezone

from apps.settings_app.services.data import confirm_password
from apps.settings_app.services.preferences import snapshot
from apps.utils import audit_constants

FORMAT = "ledgermind-personal-data-export"
VERSION = 1


def _iso(value):
    return value.isoformat() if value else None


def _profile(user) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "email_verified_at": _iso(user.email_verified_at),
        "display_name": user.display_name,
        "locale": user.locale,
        "timezone": user.timezone,
        "display_currency": user.display_currency,
        "created_at": _iso(user.created_at),
        "last_login": _iso(user.last_login),
    }


def _security(user) -> dict:
    from apps.authn.models import DeviceSession, TOTPDevice
    from apps.settings_app.models import PushSubscription, WebAuthnCredential

    totp = TOTPDevice.objects.filter(user=user).first()
    return {
        "two_step_sign_in": bool(totp and totp.confirmed_at),
        "sessions": [
            {"created_at": _iso(s.created_at), "last_seen_at": _iso(s.updated_at), "user_agent": s.user_agent, "revoked_at": _iso(s.revoked_at)}
            for s in DeviceSession.objects.filter(user=user).order_by("created_at")
        ],
        "biometric_devices": [
            {"name": c.name, "created_at": _iso(c.created_at), "last_used_at": _iso(c.last_used_at)}
            for c in WebAuthnCredential.objects.filter(user=user).order_by("created_at")
        ],
        "push_devices": [
            {"service": _host(p.endpoint), "user_agent": p.user_agent, "created_at": _iso(p.created_at), "last_success_at": _iso(p.last_success_at)}
            for p in PushSubscription.objects.filter(user=user).order_by("created_at")
        ],
    }


def _host(url: str) -> str:
    from urllib.parse import urlsplit

    return urlsplit(url).hostname or ""


def _subscription(user) -> dict | None:
    from apps.billing.models import Subscription

    sub = Subscription.objects.filter(user=user).first()
    if sub is None:
        return None
    return {
        "plan": sub.plan,
        "status": sub.status,
        "current_period_end": _iso(sub.current_period_end),
        "cancel_at_period_end": sub.cancel_at_period_end,
        "provider": sub.provider,
        "created_at": _iso(sub.created_at),
    }


def _assistant(user) -> dict:
    from apps.agent_ui.models import AgentEpisode, AgentMemoryChunk, AgentRun, AgentSuggestion, CategoryCorrection, SpendProfile

    profile = SpendProfile.objects.filter(user=user).first()
    return {
        "suggestions": list(
            AgentSuggestion.objects.filter(user=user)
            .order_by("created_at")
            .values("id", "kind", "intent", "status", "message", "response_json", "proposed_actions", "applied_results", "created_at", "updated_at")
        ),
        "feedback": list(AgentEpisode.objects.filter(user=user).order_by("created_at").values("suggestion_id", "feedback", "user_note", "created_at")),
        "category_corrections": list(
            CategoryCorrection.objects.filter(user=user).order_by("created_at").values("title_key", "txn_type", "from_category_id", "to_category_id", "created_at")
        ),
        "runs": list(
            AgentRun.objects.filter(user=user)
            .order_by("created_at")
            .values("entry", "route", "engine", "fallback", "model", "llm_calls", "input_tokens", "output_tokens", "cost_usd", "created_at")
        ),
        "memory": list(AgentMemoryChunk.objects.filter(user=user).order_by("id").values("source_type", "source_id", "text", "occurred_on")),
        "spend_profile": profile.profile_json if profile else None,
    }


def _audit_log(user) -> list[dict]:
    from actlog.models import ActLog

    return list(ActLog.objects.filter(user=user).order_by("created_at", "id").values("action", "level", "metadata", "created_at"))


def export_personal_data(*, user, password: str) -> dict:
    confirm_password(user=user, password=password)
    payload = {
        "format": FORMAT,
        "version": VERSION,
        "generated_at": timezone.now().isoformat(),
        "profile": _profile(user),
        "security": _security(user),
        "subscription": _subscription(user),
        "data": snapshot(user=user),
        "assistant": _assistant(user),
        "audit_log": _audit_log(user),  # read before this export's own event, which is logged next
    }
    log_event(
        audit_constants.SETTINGS_PERSONAL_DATA_EXPORTED,
        user=user,
        metadata={"transactions": len(payload["data"]["transactions"]), "audit_events": len(payload["audit_log"])},
    )
    return payload
