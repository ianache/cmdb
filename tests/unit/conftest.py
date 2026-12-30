import pytest

from tests.fake_issuer import IDP


@pytest.fixture(scope="session")
def idp():
    return IDP
