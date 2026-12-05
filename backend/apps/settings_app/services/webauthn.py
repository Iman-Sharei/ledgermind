"""
Biometric app unlock with WebAuthn platform authenticators (Touch ID, Face ID, Windows Hello, Android).

It opens the app lock on a device that is already signed in, like the PIN — it is not a login, and a PIN
must exist first so there is always a fallback. Every ceremony checks: a single-use challenge (5 min),
the client data type and origin, the RP id hash, user presence + user verification flags, the signature
(ES256, EdDSA, RS256) and the signature counter (going backwards means a cloned authenticator).
Registration asks for attestation "none": we need the key, not the authenticator's provenance.

The few bytes of CBOR WebAuthn uses are decoded here (definite lengths only) so no extra dependency is
needed; `cryptography` does all the crypto.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os

from actlog import log_event
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa
from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.settings_app.models import UserSettings, WebAuthnCredential
from apps.utils import audit_constants, error_codes
from apps.utils.exceptions import AppError, ConflictError, ForbiddenError, ResourceNotFoundError

logger = logging.getLogger(__name__)

CHALLENGE_TTL_SECONDS = 300
TIMEOUT_MS = 60_000
ALG_ES256, ALG_EDDSA, ALG_RS256 = -7, -8, -257
FLAG_UP, FLAG_UV, FLAG_AT = 0x01, 0x04, 0x40


class VerificationFailed(Exception):
    """Internal reason; the client only ever sees BIOMETRIC_VERIFICATION_FAILED."""


# ---------------------------------------------------------------- encoding


def b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def b64url_decode(text: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (ValueError, TypeError) as exc:
        raise VerificationFailed("bad base64url") from exc


def cbor_decode(data: bytes, offset: int = 0, depth: int = 0):
    """Decode one CBOR item at `offset` → (value, next offset). Definite lengths only (all WebAuthn uses)."""
    if depth > 16 or offset >= len(data):
        raise VerificationFailed("malformed CBOR")
    initial = data[offset]
    major, info = initial >> 5, initial & 0x1F
    offset += 1
    if major == 7:
        simple = {20: False, 21: True, 22: None}
        if info in simple:
            return simple[info], offset
        raise VerificationFailed("unsupported CBOR simple value")
    if info < 24:
        length = info
    elif info in (24, 25, 26, 27):
        size = 1 << (info - 24)
        if offset + size > len(data):
            raise VerificationFailed("truncated CBOR")
        length = int.from_bytes(data[offset : offset + size], "big")
        offset += size
    else:
        raise VerificationFailed("indefinite CBOR lengths are not supported")
    if major == 0:
        return length, offset
    if major == 1:
        return -1 - length, offset
    if major in (2, 3):
        if offset + length > len(data):
            raise VerificationFailed("truncated CBOR")
        chunk = data[offset : offset + length]
        return (chunk if major == 2 else chunk.decode("utf-8")), offset + length
    if major == 4:
        items = []
        for _ in range(length):
            item, offset = cbor_decode(data, offset, depth + 1)
            items.append(item)
        return items, offset
    if major == 5:
        out = {}
        for _ in range(length):
            key, offset = cbor_decode(data, offset, depth + 1)
            out[key], offset = cbor_decode(data, offset, depth + 1)
        return out, offset
    if major == 6:  # tag: the tagged value is what matters
        return cbor_decode(data, offset, depth + 1)
    raise VerificationFailed("unsupported CBOR type")


def _public_key_from_cose(cose: dict):
    kty, alg = cose.get(1), cose.get(3)
    if kty == 2 and alg == ALG_ES256 and cose.get(-1) == 1:
        x, y = cose.get(-2), cose.get(-3)
        if not (isinstance(x, bytes) and isinstance(y, bytes) and len(x) == len(y) == 32):
            raise VerificationFailed("bad EC2 key")
        return ec.EllipticCurvePublicNumbers(int.from_bytes(x, "big"), int.from_bytes(y, "big"), ec.SECP256R1()).public_key(), alg
    if kty == 1 and alg == ALG_EDDSA and cose.get(-1) == 6:
        return ed25519.Ed25519PublicKey.from_public_bytes(cose.get(-2) or b""), alg
    if kty == 3 and alg == ALG_RS256:
        n, e = cose.get(-1), cose.get(-2)
        if not (isinstance(n, bytes) and isinstance(e, bytes)):
            raise VerificationFailed("bad RSA key")
        return rsa.RSAPublicNumbers(int.from_bytes(e, "big"), int.from_bytes(n, "big")).public_key(), alg
    raise VerificationFailed(f"unsupported key type {kty}/{alg}")


def _verify_signature(public_key, alg: int, signature: bytes, data: bytes) -> None:
    try:
        if alg == ALG_ES256:
            public_key.verify(signature, data, ec.ECDSA(hashes.SHA256()))
        elif alg == ALG_RS256:
            public_key.verify(signature, data, padding.PKCS1v15(), hashes.SHA256())
        elif alg == ALG_EDDSA:
            public_key.verify(signature, data)
        else:
            raise VerificationFailed("unsupported algorithm")
    except (InvalidSignature, UnsupportedAlgorithm, ValueError, TypeError) as exc:
        raise VerificationFailed("bad signature") from exc


# ---------------------------------------------------------------- ceremony checks


def allowed_origins() -> set[str]:
    return set(settings.WEBAUTHN_ORIGINS or [*settings.CORS_ALLOWED_ORIGINS, settings.FRONTEND_URL.rstrip("/")])


def _user_handle(user) -> bytes:
    """Opaque, stable per user; no e-mail or id leaks into the authenticator."""
    return hmac.new(settings.SECRET_KEY.encode(), f"webauthn-user:{user.pk}".encode(), hashlib.sha256).digest()[:16]


def _challenge_key(purpose: str, user_id: int) -> str:
    return f"webauthn:{purpose}:{user_id}"


def _new_challenge(purpose: str, user_id: int) -> str:
    challenge = b64url_encode(os.urandom(32))
    cache.set(_challenge_key(purpose, user_id), challenge, timeout=CHALLENGE_TTL_SECONDS)
    return challenge


def _pop_challenge(purpose: str, user_id: int) -> bytes:
    key = _challenge_key(purpose, user_id)
    challenge = cache.get(key)
    cache.delete(key)  # single use, even when the verification below fails
    if not challenge:
        raise VerificationFailed("no pending challenge")
    return b64url_decode(challenge)


def _check_client_data(client_data_json: bytes, *, expected_type: str, challenge: bytes) -> None:
    try:
        data = json.loads(client_data_json)
    except (ValueError, UnicodeDecodeError) as exc:
        raise VerificationFailed("bad client data") from exc
    if not isinstance(data, dict) or data.get("type") != expected_type:
        raise VerificationFailed("wrong ceremony type")
    if not hmac.compare_digest(b64url_decode(str(data.get("challenge", ""))), challenge):
        raise VerificationFailed("challenge mismatch")
    if data.get("origin") not in allowed_origins():
        raise VerificationFailed(f"origin {data.get('origin')!r} not allowed")
    if data.get("crossOrigin"):
        raise VerificationFailed("cross-origin ceremony")


def _parse_authenticator_data(auth: bytes) -> dict:
    if len(auth) < 37:
        raise VerificationFailed("short authenticator data")
    flags = auth[32]
    out = {"rp_id_hash": auth[:32], "flags": flags, "sign_count": int.from_bytes(auth[33:37], "big")}
    if flags & FLAG_AT:
        if len(auth) < 55:
            raise VerificationFailed("short attested credential data")
        cred_len = int.from_bytes(auth[53:55], "big")
        if 55 + cred_len > len(auth):
            raise VerificationFailed("truncated credential id")
        out["credential_id"] = auth[55 : 55 + cred_len]
        out["cose"], _ = cbor_decode(auth, 55 + cred_len)
    return out


def _check_rp_and_flags(auth: dict) -> None:
    if not hmac.compare_digest(auth["rp_id_hash"], hashlib.sha256(settings.WEBAUTHN_RP_ID.encode()).digest()):
        raise VerificationFailed("RP id mismatch")
    if not auth["flags"] & FLAG_UP or not auth["flags"] & FLAG_UV:
        raise VerificationFailed("user presence / verification missing")


def _failed(user, *, purpose: str, reason: str) -> ForbiddenError:
    logger.info("WebAuthn %s failed for user %s: %s", purpose, user.id, reason)
    if purpose == "unlock":
        log_event(audit_constants.SETTINGS_BIOMETRIC_UNLOCK_FAILED, user=user, metadata={})
    return ForbiddenError(detail="Biometric verification failed.", code=error_codes.BIOMETRIC_VERIFICATION_FAILED)


# ---------------------------------------------------------------- use cases


def list_credentials(*, user):
    return WebAuthnCredential.objects.filter(user=user)


def registration_options(*, user) -> dict:
    prefs = UserSettings.objects.filter(user=user).first()
    if prefs is None or not prefs.pin_hash:
        raise AppError("Set a PIN first: it stays the fallback when biometrics are unavailable.", code=error_codes.PIN_NOT_SET)
    return {
        "rp": {"id": settings.WEBAUTHN_RP_ID, "name": settings.WEBAUTHN_RP_NAME},
        "user": {"id": b64url_encode(_user_handle(user)), "name": user.email, "displayName": user.display_name or user.email},
        "challenge": _new_challenge("register", user.id),
        "pubKeyCredParams": [{"type": "public-key", "alg": alg} for alg in (ALG_ES256, ALG_EDDSA, ALG_RS256)],
        "timeout": TIMEOUT_MS,
        "attestation": "none",
        "authenticatorSelection": {"authenticatorAttachment": "platform", "userVerification": "required", "residentKey": "discouraged"},
        "excludeCredentials": [{"type": "public-key", "id": c.credential_id} for c in list_credentials(user=user)],
    }


def register_credential(*, user, credential: dict, name: str = "") -> WebAuthnCredential:
    try:
        challenge = _pop_challenge("register", user.id)
        response = credential["response"]
        client_data = b64url_decode(response["clientDataJSON"])
        _check_client_data(client_data, expected_type="webauthn.create", challenge=challenge)
        attestation, _ = cbor_decode(b64url_decode(response["attestationObject"]))
        if not isinstance(attestation, dict) or not isinstance(attestation.get("authData"), bytes):
            raise VerificationFailed("bad attestation object")
        auth = _parse_authenticator_data(attestation["authData"])
        _check_rp_and_flags(auth)
        if "credential_id" not in auth:
            raise VerificationFailed("no attested credential")
        public_key, alg = _public_key_from_cose(auth["cose"])
        credential_id = b64url_encode(auth["credential_id"])
        if credential.get("id") != credential_id:
            raise VerificationFailed("credential id mismatch")
    except (VerificationFailed, KeyError, TypeError) as exc:
        raise _failed(user, purpose="register", reason=str(exc)) from exc
    der = public_key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    try:
        with transaction.atomic():
            obj = WebAuthnCredential.objects.create(
                user=user,
                credential_id=credential_id,
                public_key=der,
                alg=alg,
                sign_count=auth["sign_count"],
                name=(name or "")[:80],
                transports=[str(t)[:16] for t in (response.get("transports") or [])][:8],
            )
    except IntegrityError as exc:
        raise ConflictError(detail="This authenticator is already registered.", code=error_codes.BIOMETRIC_ALREADY_REGISTERED) from exc
    log_event(audit_constants.SETTINGS_BIOMETRIC_REGISTERED, user=user, metadata={"credential_id": obj.id, "alg": alg})
    return obj


def unlock_options(*, user) -> dict:
    credentials = list(list_credentials(user=user))
    if not credentials:
        raise AppError("No biometric unlock is set up on this account.", code=error_codes.BIOMETRIC_NOT_SET)
    return {
        "challenge": _new_challenge("unlock", user.id),
        "rpId": settings.WEBAUTHN_RP_ID,
        "allowCredentials": [{"type": "public-key", "id": c.credential_id, "transports": c.transports} for c in credentials],
        "userVerification": "required",
        "timeout": TIMEOUT_MS,
    }


def verify_unlock(*, user, credential: dict) -> WebAuthnCredential:
    try:
        with transaction.atomic():  # the failure audit below must survive the rollback, so it sits outside
            challenge = _pop_challenge("unlock", user.id)
            stored = WebAuthnCredential.objects.select_for_update().filter(user=user, credential_id=str(credential.get("id", ""))).first()
            if stored is None:
                raise VerificationFailed("unknown credential")
            response = credential["response"]
            client_data = b64url_decode(response["clientDataJSON"])
            _check_client_data(client_data, expected_type="webauthn.get", challenge=challenge)
            auth_bytes = b64url_decode(response["authenticatorData"])
            auth = _parse_authenticator_data(auth_bytes)
            _check_rp_and_flags(auth)
            public_key = serialization.load_der_public_key(bytes(stored.public_key))
            signed = auth_bytes + hashlib.sha256(client_data).digest()
            _verify_signature(public_key, stored.alg, b64url_decode(response["signature"]), signed)
            if (auth["sign_count"] or stored.sign_count) and auth["sign_count"] <= stored.sign_count:
                raise VerificationFailed("signature counter went backwards (cloned authenticator?)")
            stored.sign_count = auth["sign_count"]
            stored.last_used_at = timezone.now()
            stored.save(update_fields=["sign_count", "last_used_at", "updated_at"])
    except (VerificationFailed, KeyError, TypeError, ValueError) as exc:
        raise _failed(user, purpose="unlock", reason=str(exc)) from exc
    log_event(audit_constants.SETTINGS_BIOMETRIC_UNLOCKED, user=user, metadata={"credential_id": stored.id})
    return stored


def remove_credential(*, user, credential_pk: int) -> None:
    deleted, _ = WebAuthnCredential.objects.filter(user=user, id=credential_pk).delete()
    if not deleted:
        raise ResourceNotFoundError(detail="Biometric credential not found.", code=error_codes.BIOMETRIC_NOT_FOUND)
    log_event(audit_constants.SETTINGS_BIOMETRIC_REMOVED, user=user, metadata={"credential_id": credential_pk})
