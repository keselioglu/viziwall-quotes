"""Google Workspace SSO via Cloudflare Access: POST /api/auth/cloudflare."""
import json
import time

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jose import jwk, jwt

from app import cloudflare_access
from app.config import settings
from app.main import app
from app.models import User

client = TestClient(app)
ISS = f"https://{settings.cf_access_team_domain}"


def _keypair(kid):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    pub = key.public_key().public_bytes(serialization.Encoding.PEM,
                                        serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    public_jwk = jwk.construct(pub, "RS256").to_dict()
    public_jwk = {k: (v.decode() if isinstance(v, bytes) else v) for k, v in public_jwk.items()}
    public_jwk.update(kid=kid, use="sig", alg="RS256")
    return pem, public_jwk


CF_PEM, CF_JWK = _keypair("cf-1")
OTHER_PEM, _ = _keypair("cf-1")  # same kid, different key: a forgery


@pytest.fixture(autouse=True)
def _cloudflare_keys(monkeypatch):
    monkeypatch.setattr(cloudflare_access, "_fetch_keys", lambda: {"keys": [CF_JWK]})
    cloudflare_access._cache.update(keys=None, at=0.0)


def _token(email="ayse.kaya@viziwall.com", pem=CF_PEM, aud=None, iss=ISS, exp_in=600):
    now = int(time.time())
    claims = {"email": email, "aud": [aud or settings.cf_access_aud], "iss": iss, "iat": now, "exp": now + exp_in,
              "sub": "x", "type": "app"}
    return jwt.encode(claims, pem, algorithm="RS256", headers={"kid": "cf-1"})


def _login(token=None, cookie=None):
    headers = {cloudflare_access.JWT_HEADER: token} if token else {}
    cookies = {cloudflare_access.JWT_COOKIE: cookie} if cookie else {}
    client.cookies.clear()
    return client.post("/api/auth/cloudflare", headers=headers, cookies=cookies)


def test_valid_token_logs_in_and_creates_the_user_once(db):
    r = _login(_token())
    assert r.status_code == 200, r.text
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}",
                                             cloudflare_access.JWT_HEADER: _token()})
    assert me.json()["email"] == "ayse.kaya@viziwall.com" and me.json()["name"] == "Ayse Kaya"
    assert _login(_token()).status_code == 200
    assert db.query(User).filter(User.email == "ayse.kaya@viziwall.com").count() == 1


def test_existing_user_is_reused_and_email_case_ignored(db):
    db.add(User(email="owner@viziwall.com", name="Owner", hashed_password="x"))
    db.commit()
    assert _login(_token("Owner@Viziwall.com")).status_code == 200
    assert db.query(User).filter(User.email.ilike("owner@viziwall.com")).count() == 1


def test_cookie_works_too():
    assert _login(cookie=_token("cookie@viziwall.com")).status_code == 200


@pytest.mark.parametrize("token", [
    None,
    "not-a-jwt",
    _token(pem=OTHER_PEM),                      # forged signature
    _token(aud="another-app"),                  # token for another Access app
    _token(iss="https://evil.cloudflareaccess.com"),
    _token(exp_in=-60),                         # expired
    _token("someone@gmail.com"),                # not a viziwall account
    _token("x@notviziwall.com"),
])
def test_bad_tokens_are_refused(token):
    assert _login(token).status_code == 403  # the Cloudflare gate refuses it before the login endpoint


@pytest.mark.parametrize("path", ["/", "/login", "/quote/VZW-2026-0001", "/api/customers", "/api/auth/me",
                                  "/assets/x.js"])
def test_gate_blocks_requests_without_cloudflare(path):
    client.cookies.clear()
    assert client.get(path).status_code == 403
    assert client.get(path, headers={cloudflare_access.JWT_HEADER: _token(pem=OTHER_PEM)}).status_code == 403
    assert client.get(path, headers={cloudflare_access.JWT_HEADER: _token("a@gmail.com")}).status_code == 403


def test_gate_lets_cloudflare_requests_through_and_health_is_open():
    client.cookies.clear()
    assert client.get("/health").status_code == 200
    r = client.get("/quote/NOPE-1", headers={cloudflare_access.JWT_HEADER: _token()})
    assert r.status_code == 404 and r.json()["detail"] == "Quotation not found"
    assert client.get("/api/customers", headers={cloudflare_access.JWT_HEADER: _token()}).status_code == 401  # app login


def test_register_endpoint_is_gone():
    r = client.post("/api/auth/register", json={"email": "x@viziwall.com", "name": "X", "password": "p"},
                    headers={cloudflare_access.JWT_HEADER: _token()})
    assert r.status_code in (404, 405)


def test_gate_can_be_switched_off_for_local_development(monkeypatch):
    monkeypatch.setattr(settings, "require_cf_access", False)
    client.cookies.clear()
    assert client.get("/api/customers").status_code == 401  # no gate, only the app login


def test_disabled_user_is_refused(db):
    db.add(User(email="gone@viziwall.com", name="Gone", hashed_password="x", is_active=False))
    db.commit()
    assert _login(_token("gone@viziwall.com")).status_code == 403
