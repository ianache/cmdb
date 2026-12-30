"""Validates OpenID Connect bearer tokens against the issuer's published keys."""
import logging
import threading
import time
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx
import jwt

from app.config import optional, required
from app.domain.context import ROLES, Principal
from app.domain.exceptions import AuthUnavailableError, UnauthenticatedError

logger = logging.getLogger("uvicorn.error")

# Asymmetric only, and tied to the type of the key, so a token cannot choose how it is checked.
ALGORITHMS = {
    "RSA": ["RS256", "RS384", "RS512", "PS256", "PS384", "PS512"],
    "EC": ["ES256", "ES384", "ES512"],
    "OKP": ["EdDSA"],
}
REFRESH_SECONDS = 300
RETRY_SECONDS = 10  # the most often the issuer is asked, whatever the tokens say
MAX_AGE_SECONDS = 24 * 3600  # how long known keys survive an issuer that does not answer
LEEWAY_SECONDS = 30
MAX_SUBJECT = 255


class KeyStore:
    def __init__(self, fetch: Callable[[], dict]) -> None:
        self._fetch = fetch
        self._lock = threading.Lock()
        self._keys: dict[str | None, jwt.PyJWK] = {}
        self._loaded_at = self._tried_at = float("-inf")
        self._reachable = False

    def get(self, kid: str | None) -> jwt.PyJWK:
        age = time.monotonic() - self._loaded_at
        if (key := self._find(kid)) and age <= MAX_AGE_SECONDS:
            if age >= REFRESH_SECONDS:
                self._refresh_in_background()
            return key
        with self._lock:
            self._refresh_if_due()
            if time.monotonic() - self._loaded_at > MAX_AGE_SECONDS:
                self._keys = {}
            if key := self._find(kid):
                return key
            if not self._reachable:
                raise AuthUnavailableError("The identity provider is not answering, retry later")
            raise UnauthenticatedError("The token was signed with an unknown key")

    def _refresh_in_background(self) -> None:
        """Known keys keep working while the issuer answers, however long it takes."""
        if not self._lock.acquire(blocking=False):
            return

        def run():
            try:
                self._refresh_if_due()
            finally:
                self._lock.release()

        try:
            threading.Thread(target=run, daemon=True).start()
        except RuntimeError:
            self._lock.release()

    def _find(self, kid: str | None) -> jwt.PyJWK | None:
        keys = self._keys
        if kid is None and len(keys) == 1:
            return next(iter(keys.values()))
        return keys.get(kid)

    def _refresh_if_due(self) -> None:
        """Call it holding the lock."""
        started = time.monotonic()
        if started - self._tried_at < RETRY_SECONDS:
            return
        try:
            keys = jwt.PyJWKSet.from_dict(self._fetch()).keys
            self._keys = {k.key_id: k for k in keys if k.public_key_use in (None, "sig")}
            self._loaded_at, self._reachable = started, True
        except Exception:
            self._reachable = False
            logger.exception("Could not load the signing keys")
        finally:
            self._tried_at = time.monotonic()


def _check_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost")):
        raise ValueError(f"{url} must use https")
    return url


def _get_json(url: str) -> dict:
    response = httpx.get(url, timeout=5)
    response.raise_for_status()
    return response.json()


def _claim(claims: dict, path: str):
    """The claim called `path`, or the nested one it spells with dots."""
    if path in claims:
        return claims[path]
    value = claims
    for part in path.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    return value


class TokenVerifier:
    def __init__(self, issuer: str, audience: str, jwks_url: str | None = None, roles_claim: str = "roles") -> None:
        self._issuer = _check_url(issuer)
        self._audience = audience
        self._jwks_url = jwks_url and _check_url(jwks_url)
        self._roles_claim = roles_claim
        self._keys = KeyStore(self._fetch_keys)

    @classmethod
    def from_env(cls, audience: str = "OIDC_AUDIENCE") -> "TokenVerifier":
        return cls(
            required("OIDC_ISSUER"),
            required(audience),
            optional("OIDC_JWKS_URL"),
            optional("OIDC_ROLES_CLAIM") or "roles",
        )

    def _fetch_keys(self) -> dict:
        if self._jwks_url:
            return _get_json(self._jwks_url)
        document = _get_json(self._issuer.rstrip("/") + "/.well-known/openid-configuration")
        if document.get("issuer") != self._issuer:
            raise ValueError("The discovery document belongs to another issuer")
        return _get_json(_check_url(document["jwks_uri"]))

    def verify(self, token: str) -> Principal:
        try:
            key = self._keys.get(jwt.get_unverified_header(token).get("kid"))
            claims = jwt.decode(
                token,
                key.key,
                algorithms=ALGORITHMS.get(key.key_type, []),
                issuer=self._issuer,
                audience=self._audience,
                leeway=LEEWAY_SECONDS,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except (jwt.PyJWTError, UnicodeError) as exc:
            raise UnauthenticatedError("The token is not valid") from exc
        subject = claims["sub"]
        if not 0 < len(subject) <= MAX_SUBJECT:
            raise UnauthenticatedError("The token has no usable subject")
        principal = Principal(subject, self._name(claims), self._roles(claims))
        try:
            f"{principal.subject}{principal.name}".encode()
        except UnicodeError as exc:
            raise UnauthenticatedError("The token names its subject with invalid text") from exc
        return principal

    @staticmethod
    def _name(claims: dict) -> str | None:
        for claim in ("preferred_username", "name", "client_id", "azp"):
            if isinstance(value := claims.get(claim), str) and value:
                return value[:255]
        return None

    def _roles(self, claims: dict) -> frozenset[str]:
        value = _claim(claims, self._roles_claim)
        if isinstance(value, str):
            value = value.split()
        if not isinstance(value, list):
            return frozenset()
        return frozenset(role for role in value if isinstance(role, str) and role in ROLES)
