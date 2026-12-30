"""Runs before any `app` import: the application refuses to start without its configuration."""
import os

import pytest

from scripts.dev_idp import AUDIENCE, DevIdp

IDP = DevIdp().start()
os.environ["OIDC_ISSUER"] = IDP.issuer
os.environ["OIDC_AUDIENCE"] = AUDIENCE
os.environ.pop("OIDC_JWKS_URL", None)
os.environ.pop("OIDC_ROLES_CLAIM", None)
# Unit tests never connect; integration tests need a real one.
os.environ.setdefault("DATABASE_URL", "mysql+pymysql://not-configured@127.0.0.1:1/none")


@pytest.fixture(scope="session")
def idp():
    return IDP
