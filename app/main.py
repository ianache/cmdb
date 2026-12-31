import logging
import time

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.api.deps import require
from app.api.errors import (
    domain_error_handler,
    domain_error_response,
    validation_error_handler,
)
from app.api.v1 import (
    agreements,
    audit,
    baselines,
    catalogs,
    changes,
    cis,
    findings,
    functionalities,
    impact,
    indicators,
    offerings,
    parties,
    rels,
    sources,
    trace,
    verifications,
)
from app.auth import TokenVerifier
from app.domain.context import Principal
from app.domain.exceptions import DomainError, UnauthenticatedError
from app.observability import log_call, new_request_id

# The API documentation says nothing the public repository does not. Everything else needs a token.
PUBLIC_PATHS = {"/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"}

app = FastAPI(title="CMDB Traceability API", version="0.2.0")
app.state.verifier = TokenVerifier.from_env()
app.add_exception_handler(DomainError, domain_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
for module in (
    catalogs, cis, parties, offerings, rels, functionalities, trace, impact, changes, sources, verifications, baselines,
    agreements, findings, indicators, audit,
):
    app.include_router(module.router, dependencies=[Depends(require("read"))])


async def _authenticate(request: Request) -> Principal:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise UnauthenticatedError("Send a token in the Authorization header: Bearer <token>")
    return await run_in_threadpool(request.app.state.verifier.verify, token)


@app.middleware("http")
async def request_context(request: Request, call_next):
    started = time.perf_counter()
    request_id = request.state.request_id = new_request_id(request.headers.get("X-Request-ID"))
    request.state.error_code = request.state.principal = None
    try:
        if request.scope["path"] not in PUBLIC_PATHS:
            request.state.principal = await _authenticate(request)
        response = await call_next(request)
    except DomainError as exc:
        response = domain_error_response(request, exc)
    except Exception:
        logging.getLogger("uvicorn.error").exception("Unhandled error, request_id=%s", request_id)
        request.state.error_code = "INTERNAL_ERROR"
        response = JSONResponse(status_code=500, content={"detail": {"code": "INTERNAL_ERROR"}})
    route = request.scope.get("route")
    log_call(
        request_id=request_id,
        started=started,
        error_code=request.state.error_code,
        actor=request.state.principal and request.state.principal.subject,
        endpoint=f"{request.method} {getattr(route, 'path', request.url.path)}",
    )
    response.headers["X-Request-ID"] = request_id
    return response
