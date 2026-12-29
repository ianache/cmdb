from fastapi import FastAPI

from app.api.errors import domain_error_handler
from app.api.v1 import catalogs, functionalities, impact, rels, trace
from app.domain.exceptions import DomainError

app = FastAPI(title="CMDB Traceability API", version="0.1.0")
app.add_exception_handler(DomainError, domain_error_handler)
for module in (catalogs, rels, functionalities, trace, impact):
    app.include_router(module.router)
