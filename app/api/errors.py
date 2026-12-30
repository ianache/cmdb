from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.domain.exceptions import DomainError


def error_detail(exc: DomainError) -> dict:
    detail = {"code": exc.code, "message": str(exc)}
    if exc.retryable:
        detail["retryable"] = True
    return detail


def domain_error_response(request: Request, exc: DomainError) -> JSONResponse:
    request.state.error_code = exc.code
    headers = {"WWW-Authenticate": "Bearer"} if exc.http_status == 401 else None
    return JSONResponse(status_code=exc.http_status, content={"detail": error_detail(exc)}, headers=headers)


async def domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
    return domain_error_response(request, exc)


def _printable(value) -> str:
    return str(value).encode("utf-8", "replace").decode("utf-8")


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Like FastAPI's 422, but without echoing the input, which may not be encodable."""
    request.state.error_code = "INVALID_ARGUMENT"
    detail = [
        {"loc": [_printable(part) for part in e["loc"]], "msg": _printable(e["msg"]), "type": e["type"]}
        for e in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": detail})
