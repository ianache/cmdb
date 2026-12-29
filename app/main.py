from fastapi import FastAPI
from app.api.v1.rels import router as rels_router

app = FastAPI(title="CMDB Traceability API", version="0.1.0")
app.include_router(rels_router)
