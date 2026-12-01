"""Log in with the identity Cloudflare Access already checked (Google Workspace SSO).

Cloudflare Access sits in front of admin.viziwall.com and adds a signed JWT to every request it lets
through: header Cf-Access-Jwt-Assertion (and cookie CF_Authorization). It is only trusted after its
RS256 signature is checked against the team's public keys, with our application's audience (AUD) tag
and the team issuer, so a forged header (e.g. a request that reaches the origin without Cloudflare)
gets nowhere. Only emails in settings.sso_email_domain are accepted.
"""
import json
import threading
import time
import urllib.request

from jose import JWTError, jwt

from app.config import settings

JWT_HEADER = "Cf-Access-Jwt-Assertion"
JWT_COOKIE = "CF_Authorization"
_CERTS_TTL = 3600
_lock = threading.Lock()
_cache = {"keys": None, "at": 0.0}


class AccessError(Exception):
    pass


def _issuer():
    return f"https://{settings.cf_access_team_domain}"


def _fetch_keys():
    with urllib.request.urlopen(f"{_issuer()}/cdn-cgi/access/certs", timeout=10) as r:
        return json.load(r)


def _keys(force=False):
    with _lock:
        if force or not _cache["keys"] or time.time() - _cache["at"] > _CERTS_TTL:
            _cache["keys"], _cache["at"] = _fetch_keys(), time.time()
        return _cache["keys"]


def verified_email(token: str) -> str:
    """The lower-cased email from a valid Cloudflare Access JWT for this app; AccessError otherwise."""
    if not token:
        raise AccessError("no Cloudflare Access token")
    if not settings.cf_access_team_domain or not settings.cf_access_aud:
        raise AccessError("Cloudflare Access login is not configured")
    try:
        kid = jwt.get_unverified_header(token).get("kid")
        keys = _keys()
        if kid not in {k.get("kid") for k in keys.get("keys", [])}:
            keys = _keys(force=True)  # Cloudflare rotated its keys
        claims = jwt.decode(token, keys, algorithms=["RS256"], audience=settings.cf_access_aud, issuer=_issuer())
    except (JWTError, OSError, ValueError) as e:
        raise AccessError(f"invalid Cloudflare Access token: {e}") from e
    email = (claims.get("email") or "").strip().lower()
    domain = settings.sso_email_domain.lower().lstrip("@")
    if not email or not email.endswith("@" + domain):
        raise AccessError(f"only @{domain} accounts can sign in")
    return email
