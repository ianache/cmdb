"""The MCP server over HTTP, for callers with a token: `uvicorn app.mcp_http:app --port 8001`.

Each call acts as the subject of its own token, with the roles the token carries.
"""
from fastmcp.server.auth import AccessToken, RemoteAuthProvider
from fastmcp.server.auth import TokenVerifier as FastMCPTokenVerifier
from pydantic import AnyHttpUrl
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from app.api.errors import error_detail
from app.auth import TokenVerifier
from app.config import required
from app.domain.exceptions import AuthUnavailableError, UnauthenticatedError
from app.mcp_server import mcp

verifier = TokenVerifier.from_env("MCP_AUDIENCE")


class BearerTokens(FastMCPTokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            principal = await run_in_threadpool(verifier.verify, token)
        except UnauthenticatedError:
            return None
        return AccessToken(
            token=token, client_id=principal.subject, subject=principal.subject, scopes=[],
            claims={"principal": principal},
        )


class IssuerDown:
    """Answers 503 when a token cannot be checked, so that clients retry instead of logging in again."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        try:
            await self.app(scope, receive, send)
        except AuthUnavailableError as exc:
            await JSONResponse({"detail": error_detail(exc)}, exc.http_status)(scope, receive, send)


app = mcp.http_app(
    auth=RemoteAuthProvider(
        token_verifier=BearerTokens(),
        authorization_servers=[AnyHttpUrl(required("OIDC_ISSUER"))],
        base_url=required("MCP_PUBLIC_URL"),
        scopes_supported=["openid"],
        resource_name="CMDB",
    ),
    stateless_http=True,
)
app.add_middleware(IssuerDown)  # outside the authentication
