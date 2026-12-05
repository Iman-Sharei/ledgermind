"""Biometric app unlock, exercised with a software WebAuthn authenticator (no browser needed)."""

import base64
import hashlib
import json
import os

import pytest
from actlog.models import ActLog
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from rest_framework.test import APIClient

from apps.settings_app.models import WebAuthnCredential
from apps.settings_app.services.preferences import set_pin
from apps.utils import error_codes

ORIGIN = "http://localhost:3000"  # in the test CORS origins
ES256, EDDSA, RS256 = -7, -8, -257


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def cbor(value) -> bytes:
    def head(major, n):
        if n < 24:
            return bytes([major << 5 | n])
        for info, size in ((24, 1), (25, 2), (26, 4), (27, 8)):
            if n < 1 << (8 * size):
                return bytes([major << 5 | info]) + n.to_bytes(size, "big")
        raise ValueError(n)

    if isinstance(value, bool):
        return b"\xf5" if value else b"\xf4"
    if isinstance(value, int):
        return head(0, value) if value >= 0 else head(1, -1 - value)
    if isinstance(value, bytes):
        return head(2, len(value)) + value
    if isinstance(value, str):
        return head(3, len(value.encode())) + value.encode()
    if isinstance(value, dict):
        return head(5, len(value)) + b"".join(cbor(k) + cbor(v) for k, v in value.items())
    raise TypeError(value)


class SoftAuthenticator:
    def __init__(self, alg: int = ES256):
        self.alg, self.counter, self.cred_id = alg, 0, os.urandom(16)
        if alg == ES256:
            self.key = ec.generate_private_key(ec.SECP256R1())
        elif alg == EDDSA:
            self.key = ed25519.Ed25519PrivateKey.generate()
        else:
            self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def cose(self) -> dict:
        pub = self.key.public_key()
        if self.alg == ES256:
            n = pub.public_numbers()
            return {1: 2, 3: ES256, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")}
        if self.alg == EDDSA:
            return {1: 1, 3: EDDSA, -1: 6, -2: pub.public_bytes(Encoding.Raw, PublicFormat.Raw)}
        n = pub.public_numbers()
        return {1: 3, 3: RS256, -1: n.n.to_bytes(256, "big"), -2: n.e.to_bytes(3, "big")}

    def auth_data(self, *, attested: bool, rp_id="localhost", flags=0x05, counter=None) -> bytes:
        if counter is None:  # an explicit counter simulates a copied key without touching the real one
            self.counter += 1
            counter = self.counter
        data = hashlib.sha256(rp_id.encode()).digest() + bytes([flags | (0x40 if attested else 0)]) + counter.to_bytes(4, "big")
        if attested:
            data += b"\0" * 16 + len(self.cred_id).to_bytes(2, "big") + self.cred_id + cbor(self.cose())
        return data

    @staticmethod
    def client_data(kind: str, challenge: str, origin: str) -> bytes:
        return json.dumps({"type": kind, "challenge": challenge, "origin": origin}).encode()

    def create(self, options, *, origin=ORIGIN, rp_id="localhost", flags=0x05, kind="webauthn.create", cred_id=None):
        cd = self.client_data(kind, options["challenge"], origin)
        att = cbor({"fmt": "none", "attStmt": {}, "authData": self.auth_data(attested=True, rp_id=rp_id, flags=flags)})
        return {"id": b64(cred_id or self.cred_id), "type": "public-key", "response": {"clientDataJSON": b64(cd), "attestationObject": b64(att), "transports": ["internal"]}}

    def get(self, options, *, origin=ORIGIN, rp_id="localhost", flags=0x05, counter=None, tamper=False, kind="webauthn.get"):
        cd = self.client_data(kind, options["challenge"], origin)
        auth = self.auth_data(attested=False, rp_id=rp_id, flags=flags, counter=counter)
        signed = auth + hashlib.sha256(cd).digest()
        if self.alg == ES256:
            sig = self.key.sign(signed, ec.ECDSA(hashes.SHA256()))
        elif self.alg == EDDSA:
            sig = self.key.sign(signed)
        else:
            sig = self.key.sign(signed, padding.PKCS1v15(), hashes.SHA256())
        if tamper:
            sig = sig[:-1] + bytes([sig[-1] ^ 1])
        return {"id": b64(self.cred_id), "type": "public-key", "response": {"clientDataJSON": b64(cd), "authenticatorData": b64(auth), "signature": b64(sig)}}


def _register(api, device, **kw):
    options = api.post("/api/settings/biometric/register/options/").json()
    return api.post("/api/settings/biometric/register/", {**device.create(options, **kw), "name": "Test device"}, format="json")


def _unlock(api, device, **kw):
    options = api.post("/api/settings/biometric/unlock/options/").json()
    return api.post("/api/settings/biometric/unlock/", device.get(options, **kw), format="json")


@pytest.fixture
def pinned(user):
    set_pin(user=user, pin="2468")
    return user


@pytest.mark.django_db
@pytest.mark.parametrize("alg", [ES256, EDDSA, RS256])
def test_register_then_unlock_with_each_algorithm(api, pinned, alg):
    device = SoftAuthenticator(alg)
    res = _register(api, device)
    assert res.status_code == 201, res.content
    assert [c["name"] for c in api.get("/api/settings/biometric/").json()] == ["Test device"]
    options = api.post("/api/settings/biometric/unlock/options/").json()
    assert options["rpId"] == "localhost" and options["allowCredentials"][0]["id"] == b64(device.cred_id)
    ok = api.post("/api/settings/biometric/unlock/", device.get(options), format="json")
    assert ok.status_code == 200 and ok.json() == {"unlocked": True}
    stored = WebAuthnCredential.objects.get(user=pinned)
    assert stored.sign_count == device.counter and stored.last_used_at is not None
    assert ActLog.objects.filter(user=pinned, action="SETTINGS_BIOMETRIC_UNLOCKED").exists()


@pytest.mark.django_db
def test_registration_needs_a_pin_and_a_valid_ceremony(api, user):
    res = api.post("/api/settings/biometric/register/options/")
    assert res.status_code == 400 and res.json()["code"] == error_codes.PIN_NOT_SET
    set_pin(user=user, pin="2468")
    device = SoftAuthenticator()
    for bad in (
        {"origin": "https://evil.example"},
        {"rp_id": "evil.example"},
        {"flags": 0x01},  # presence without user verification
        {"kind": "webauthn.get"},  # an assertion replayed as a registration
        {"cred_id": os.urandom(16)},  # id that is not the attested one
    ):
        res = _register(api, device, **bad)
        assert res.status_code == 403 and res.json()["code"] == error_codes.BIOMETRIC_VERIFICATION_FAILED, bad
    assert not WebAuthnCredential.objects.exists()
    stale = device.create({"challenge": b64(os.urandom(32))})  # no pending challenge for this one
    assert api.post("/api/settings/biometric/register/", stale, format="json").status_code == 403
    assert _register(api, device).status_code == 201
    again = _register(api, device)
    assert again.status_code == 409 and again.json()["code"] == error_codes.BIOMETRIC_ALREADY_REGISTERED


@pytest.mark.django_db
def test_unlock_rejects_every_kind_of_forgery(api, pinned, other_user):
    device = SoftAuthenticator()
    assert _register(api, device).status_code == 201
    for bad in ({"origin": "https://evil.example"}, {"rp_id": "evil.example"}, {"flags": 0x01}, {"tamper": True}, {"kind": "webauthn.create"}):
        res = _unlock(api, device, **bad)
        assert res.status_code == 403 and res.json()["code"] == error_codes.BIOMETRIC_VERIFICATION_FAILED, bad
    assert _unlock(api, device).status_code == 200
    cloned = _unlock(api, device, counter=1)  # counter went backwards: a copied key
    assert cloned.status_code == 403
    stranger_device = SoftAuthenticator()
    assert _unlock(api, stranger_device).status_code == 403  # not one of my credentials
    assert ActLog.objects.filter(user=pinned, action="SETTINGS_BIOMETRIC_UNLOCK_FAILED").count() == 7

    # a captured assertion is single-use: its challenge is gone
    options = api.post("/api/settings/biometric/unlock/options/").json()
    assertion = device.get(options)
    assert api.post("/api/settings/biometric/unlock/", assertion, format="json").status_code == 200
    assert api.post("/api/settings/biometric/unlock/", assertion, format="json").status_code == 403

    # another user cannot use my credential, even with a valid signature for their own challenge
    other = APIClient()
    other.force_authenticate(user=other_user)
    other_options = {"challenge": b64(os.urandom(32))}
    assert other.post("/api/settings/biometric/unlock/", device.get(other_options), format="json").status_code in (400, 403)


@pytest.mark.django_db
def test_malformed_input_is_a_clean_403_not_a_crash(api, pinned):
    device = SoftAuthenticator()
    assert _register(api, device).status_code == 201
    options = api.post("/api/settings/biometric/unlock/options/").json()
    good = device.get(options)
    for field, value in (("authenticatorData", "!!!"), ("authenticatorData", b64(b"short")), ("clientDataJSON", b64(b"not json"))):
        api.post("/api/settings/biometric/unlock/options/")
        broken = {**good, "response": {**good["response"], field: value}}
        assert api.post("/api/settings/biometric/unlock/", broken, format="json").status_code == 403
    options = api.post("/api/settings/biometric/register/options/").json()
    junk = {**device.create(options), "response": {"clientDataJSON": good["response"]["clientDataJSON"], "attestationObject": b64(b"\xff\xff")}}
    assert api.post("/api/settings/biometric/register/", junk, format="json").status_code == 403


@pytest.mark.django_db
def test_list_and_remove_are_scoped_to_the_user(api, pinned, other_user):
    res = api.post("/api/settings/biometric/unlock/options/")
    assert res.status_code == 400 and res.json()["code"] == error_codes.BIOMETRIC_NOT_SET
    assert _register(api, SoftAuthenticator()).status_code == 201
    [cred] = api.get("/api/settings/biometric/").json()
    other = APIClient()
    other.force_authenticate(user=other_user)
    assert other.delete(f"/api/settings/biometric/{cred['id']}/").status_code == 404
    assert api.delete(f"/api/settings/biometric/{cred['id']}/").status_code == 204
    assert api.get("/api/settings/biometric/").json() == []
