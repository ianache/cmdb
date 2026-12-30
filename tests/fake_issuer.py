"""Points the application at a local issuer. The unit and integration packages import it before `app`,
which refuses to start without its configuration; tests/e2e uses the real one."""
import os

from tests.idp import AUDIENCE, DevIdp

IDP = DevIdp().start()
os.environ["OIDC_ISSUER"] = IDP.issuer
os.environ["OIDC_AUDIENCE"] = AUDIENCE
os.environ["MCP_AUDIENCE"] = "cmdb-mcp"
os.environ["MCP_PUBLIC_URL"] = "http://127.0.0.1:8001"
os.environ.pop("OIDC_JWKS_URL", None)
os.environ.pop("OIDC_ROLES_CLAIM", None)
# Unit tests never connect; integration tests need a real one.
os.environ.setdefault("DATABASE_URL", "mysql+pymysql://not-configured@127.0.0.1:1/none")
