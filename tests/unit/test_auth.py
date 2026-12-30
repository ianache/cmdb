import threading
import time

import httpx
import jwt
import pytest

from app import auth
from app.auth import KeyStore, TokenVerifier
from app.domain.exceptions import AuthUnavailableError, UnauthenticatedError
from scripts.dev_idp import AUDIENCE, DevIdp


@pytest.fixture
def verifier(idp):
    return TokenVerifier(idp.issuer, AUDIENCE)


def test_valid_token_gives_subject_name_and_known_roles(verifier, idp):
    principal = verifier.verify(idp.token("ana", "cmdb-editor", "other-app-role"))
    assert (principal.subject, principal.name, principal.roles) == ("ana", "ana", frozenset({"cmdb-editor"}))
    assert principal.can("write") and not principal.can("catalog")


@pytest.mark.parametrize("claims", [
    {"iss": "https://other.example"}, {"aud": "other-api"}, {"exp": int(time.time()) - 120},
    {"nbf": int(time.time()) + 600}, {"sub": ""}, {"sub": "x" * 256}, {"sub": None}, {"exp": None}, {"sub": 5},
])
def test_wrong_claims_are_rejected(verifier, idp, claims):
    with pytest.raises(UnauthenticatedError):
        verifier.verify(idp.token("ana", "cmdb-admin", **claims))


@pytest.mark.parametrize("missing", ["iss", "aud", "exp", "sub"])
def test_missing_claims_are_rejected(verifier, idp, missing):
    claims = jwt.decode(idp.token("ana"), options={"verify_signature": False})
    del claims[missing]
    with pytest.raises(UnauthenticatedError):
        verifier.verify(jwt.encode(claims, idp.key, "RS256", headers={"kid": idp.kid}))


def test_forged_tokens_are_rejected(verifier, idp):
    claims = jwt.decode(idp.token("ana", "cmdb-admin"), options={"verify_signature": False})
    head = {"kid": idp.kid}
    impostor = DevIdp()
    impostor.issuer, impostor.kid = idp.issuer, idp.kid
    ec = jwt.algorithms.ECAlgorithm.from_jwk(
        '{"kty":"EC","crv":"P-256","x":"f83OJ3D2xF1Bg8vub9tLe1gHMzV76e8Tus9uPHvRVEU",'
        '"y":"x_FEzRu9m36HLN_tue659LNpXW6pCyStikYjKIWI5a0","d":"jpsQnnGQmL-YBIffH1136cspYG6-0iY7X1fCE9-E9LI"}')
    for token in (
        impostor.token("ana", "cmdb-admin"),
        jwt.encode(claims, None, "none", headers=head),
        jwt.encode(claims, "x" * 40, "HS256", headers=head),
        jwt.encode(claims, ec, "ES256", headers=head),
        jwt.encode(claims, idp.key, "RS256", headers={"kid": "unknown"}),
        "", "a.b.c", "é", idp.token("ana")[:-4] + "AAAA",
    ):
        with pytest.raises(UnauthenticatedError):
            verifier.verify(token)


@pytest.mark.parametrize("claim, value", [
    ("realm_access.roles", {"realm_access": {"roles": ["cmdb-admin"]}}),
    ("https://cmdb.example/roles", {"https://cmdb.example/roles": ["cmdb-admin"]}),
    ("scope", {"scope": "openid cmdb-admin"}),
])
def test_roles_claim_is_configurable(idp, claim, value):
    verifier = TokenVerifier(idp.issuer, AUDIENCE, roles_claim=claim)
    assert verifier.verify(idp.token("ana", **value)).roles == {"cmdb-admin"}


@pytest.mark.parametrize("roles", [None, 5, {"a": 1}, [1, None], "cmdb"])
def test_unusable_roles_grant_nothing(verifier, idp, roles):
    assert not verifier.verify(idp.token("ana", **{"roles": roles})).can("read")


class Source:
    def __init__(self, idp):
        self.keys, self.calls, self.down = idp.jwks(), 0, False

    def __call__(self):
        self.calls += 1
        if self.down:
            raise httpx.ConnectError("down")
        return self.keys


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: now[0])
    return now


def test_unknown_key_ids_do_not_hammer_the_provider(idp, clock):
    source = Source(idp)
    store = KeyStore(source)
    for i in range(20):
        with pytest.raises(UnauthenticatedError):
            store.get(f"unknown-{i}")
    assert source.calls == 1


def test_rotated_keys_are_picked_up(idp, clock):
    source, new = Source(idp), DevIdp()
    store = KeyStore(source)
    store.get(idp.kid)
    source.keys = new.jwks()
    clock[0] += auth.RETRY_SECONDS
    assert store.get(new.kid)
    with pytest.raises(UnauthenticatedError):
        store.get(idp.kid)


def test_provider_down_never_opens_access(idp, clock):
    source = Source(idp)
    source.down = True
    store = KeyStore(source)
    with pytest.raises(AuthUnavailableError):
        store.get(idp.kid)
    source.down = False
    clock[0] += auth.RETRY_SECONDS
    assert store.get(idp.kid)

    source.down = True
    clock[0] += auth.REFRESH_SECONDS + 1
    assert store.get(idp.kid), "known keys outlive a short outage"
    clock[0] += auth.MAX_AGE_SECONDS
    with pytest.raises(AuthUnavailableError):
        store.get(idp.kid)


def test_plain_http_is_only_for_this_machine():
    with pytest.raises(ValueError, match="https"):
        TokenVerifier("http://idp.example", AUDIENCE)


def test_a_hanging_provider_does_not_delay_known_keys(idp, clock):
    source, release = Source(idp), threading.Event()
    store = KeyStore(source)
    store.get(idp.kid)

    def hang():
        source.calls += 1
        release.wait(10)
        raise httpx.ReadTimeout("slow")

    store._fetch = hang
    clock[0] += auth.REFRESH_SECONDS + 1
    started = time.perf_counter()
    try:
        assert all(store.get(idp.kid) for _ in range(20))
        assert time.perf_counter() - started < 1
        assert source.calls == 2, "one refresh at a time"
    finally:
        release.set()


def test_discovery_of_another_issuer_is_refused(idp, monkeypatch):
    monkeypatch.setattr(auth, "_get_json", lambda url: {"issuer": "https://other.example", "jwks_uri": idp.issuer})
    with pytest.raises(AuthUnavailableError):
        TokenVerifier(idp.issuer, AUDIENCE).verify(idp.token("ana"))


@pytest.mark.parametrize("claims", [{"sub": "a\ud800"}, {"preferred_username": "a\ud800"}])
def test_unstorable_names_are_rejected(verifier, idp, claims):
    with pytest.raises(UnauthenticatedError):
        verifier.verify(idp.token("ana", **claims))
