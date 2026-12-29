import logging
import time

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.errors import domain_error_handler, validation_error_handler
from app.api.v1 import catalogs, functionalities, impact, rels, trace
from app.domain.exceptions import DomainError
from app.observability import log_call, new_request_id

app = FastAPI(title="CMDB Traceability API", version="0.1.0")
app.add_exception_handler(DomainError, domain_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
for module in (catalogs, rels, functionalities, trace, impact):
    app.include_router(module.router)


@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = new_request_id(request.headers.get("X-Request-ID"))
    started = time.perf_counter()
    request.state.error_code = None
    try:
        response = await call_next(request)
    except Exception:
        logging.getLogger("uvicorn.error").exception("Unhandled error, request_id=%s", request_id)
        request.state.error_code = "INTERNAL_ERROR"
        response = JSONResponse(status_code=500, content={"detail": {"code": "INTERNAL_ERROR"}})
    route = request.scope.get("route")
    log_call(
        request_id=request_id,
        started=started,
        error_code=request.state.error_code,
        endpoint=f"{request.method} {getattr(route, 'path', request.url.path)}",
    )
    response.headers["X-Request-ID"] = request_id
    return response
