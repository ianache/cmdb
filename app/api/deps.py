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
MAX_CHANGE_REF = 128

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


def _text(raw: str | None, header: str, limit: int) -> str | None:
    """Headers arrive as Latin-1; clients that send UTF-8 mean UTF-8."""
    if not raw:
        return None
    try:
        value = raw.encode("latin-1").decode("utf-8")
    except UnicodeError:
        value = raw
    if len(value) > limit:
        raise RequestValidationError([
            {"loc": ("header", header), "msg": f"At most {limit} characters", "type": "too_long"}
        ])
    return value.strip() or None


def _writer(permission: Permission):
    def context(
        request: Request,
        principal: Annotated[Principal, Depends(require(permission))],
        reason: Annotated[
            str | None, Header(alias="X-Change-Reason", description="Why the change is made; kept in the audit trail")
        ] = None,
        change_ref: Annotated[
            str | None, Header(alias="X-Change-Ref", description="Key of the change in the tool that manages them")
        ] = None,
        emergency: Annotated[
            bool, Header(alias="X-Change-Emergency", description="Go ahead without a change; it stays pending")
        ] = False,
    ) -> WriteContext:
        return WriteContext(
            principal, "REST", request.state.request_id, _text(reason, "X-Change-Reason", MAX_REASON),
            _text(change_ref, "X-Change-Ref", MAX_CHANGE_REF), emergency,
        )

    return context


Editor = Annotated[WriteContext, Depends(_writer("write"))]
CatalogAdmin = Annotated[WriteContext, Depends(_writer("catalog"))]
