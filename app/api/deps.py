from typing import Annotated

from fastapi import Depends, Header, Request, Security
from fastapi.exceptions import RequestValidationError
from fastapi.security import HTTPBearer
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.domain.context import Permission, Principal, WriteContext
from app.domain.exceptions import ForbiddenError

_KEY = {"alias": "Idempotency-Key", "min_length": 8, "max_length": 128}
MAX_REASON = 500

Db = Annotated[Session, Depends(get_db)]
RequiredKey = Annotated[str, Header(**_KEY)]
OptionalKey = Annotated[str | None, Header(**_KEY)]

# Only documents the scheme in /docs: the middleware in app/main.py has already checked the token.
_bearer = HTTPBearer(auto_error=False)


def require(permission: Permission):
    def check(request: Request, _=Security(_bearer)) -> Principal:
        principal: Principal = request.state.principal
        if not principal.can(permission):
            raise ForbiddenError(f"This needs the '{permission}' permission")
        return principal

    return check


def _reason(raw: str | None) -> str | None:
    """Headers arrive as Latin-1; clients that send UTF-8 mean UTF-8."""
    if not raw:
        return None
    try:
        reason = raw.encode("latin-1").decode("utf-8")
    except UnicodeError:
        reason = raw
    if len(reason) > MAX_REASON:
        error = {"loc": ("header", "X-Change-Reason"), "msg": f"At most {MAX_REASON} characters", "type": "too_long"}
        raise RequestValidationError([error])
    return reason


def _writer(permission: Permission):
    def context(
        request: Request,
        principal: Annotated[Principal, Depends(require(permission))],
        reason: Annotated[
            str | None, Header(alias="X-Change-Reason", description="Why the change is made; kept in the audit trail")
        ] = None,
    ) -> WriteContext:
        return WriteContext(principal, "REST", request.state.request_id, _reason(reason))

    return context


Editor = Annotated[WriteContext, Depends(_writer("write"))]
CatalogAdmin = Annotated[WriteContext, Depends(_writer("catalog"))]
