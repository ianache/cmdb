from fastapi import Request
from fastapi.responses import JSONResponse

from app.domain.exceptions import DomainError


def error_detail(exc: DomainError) -> dict:
    detail = {"code": exc.code, "message": str(exc)}
    if exc.retryable:
        detail["retryable"] = True
    return detail


async def domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
    request.state.error_code = exc.code
    return JSONResponse(status_code=exc.http_status, content={"detail": error_detail(exc)})
