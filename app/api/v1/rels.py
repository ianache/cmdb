import hashlib
import json
from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import SessionLocal, get_db
from app.domain.exceptions import (
    CiTypeMismatchError,
    ConcurrencyDeadlockError,
    RelNotFoundError,
    TemporalOverlapError,
)
from app.schemas import CreateRelRequest, SupersedeRelRequest
from app.services.impact_service import analyze_ci_impact
from app.services.rel_service import create_rel_atomic, supersede_rel_with_retry

router = APIRouter(prefix="/api/v1", tags=["cmdb"])


def _payload_hash(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _map_domain_error(exc: Exception) -> HTTPException:
    if isinstance(exc, RelNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "DOMAIN_NOT_FOUND", "message": str(exc)})
    if isinstance(exc, CiTypeMismatchError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail={"code": "DOMAIN_CI_TYPE_MISMATCH", "message": str(exc)})
    if isinstance(exc, TemporalOverlapError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail={"code": "DOMAIN_TEMPORAL_OVERLAP", "message": str(exc)})
    if isinstance(exc, ConcurrencyDeadlockError):
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail={"code": "CONCURRENCY_DEADLOCK", "retryable": True, "message": str(exc)})
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"code": "DOMAIN_ERROR", "message": str(exc)})


@router.post("/rels", status_code=status.HTTP_201_CREATED)
def create_rel(
    payload: CreateRelRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=128),
    db: Session = Depends(get_db),
):
    endpoint = "POST:/api/v1/rels"
    req_hash = _payload_hash(payload.model_dump(mode="json"))

    cached = db.execute(
        text("SELECT request_hash, response_json, status_code FROM idempotency_key WHERE idempotency_key = :k AND endpoint = :e"),
        {"k": idempotency_key, "e": endpoint},
    ).mappings().first()

    if cached:
        if cached["request_hash"] != req_hash:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={"code": "IDEMPOTENCY_KEY_REUSED"})
        return json.loads(cached["response_json"]) if isinstance(cached["response_json"], str) else cached["response_json"]

    try:
        # The idempotency lookup above already opened this session's transaction.
        result = create_rel_atomic(db, payload)
        db.execute(
            text("""
                INSERT INTO idempotency_key (idempotency_key, endpoint, request_hash, response_json, status_code)
                VALUES (:k, :e, :h, CAST(:r AS JSON), :s)
            """),
            {"k": idempotency_key, "e": endpoint, "h": req_hash, "r": json.dumps(result), "s": 201},
        )
        db.commit()
        return result
    except Exception as exc:
        raise _map_domain_error(exc) from exc


@router.post("/rels/{rel_guid}/supersede")
def supersede_rel(
    rel_guid: str,
    payload: SupersedeRelRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=128),
    db: Session = Depends(get_db),
):
    endpoint = f"POST:/api/v1/rels/{rel_guid}/supersede"
    req_hash = _payload_hash(payload.model_dump(mode="json"))

    cached = db.execute(
        text("SELECT request_hash, response_json FROM idempotency_key WHERE idempotency_key = :k AND endpoint = :e"),
        {"k": idempotency_key, "e": endpoint},
    ).mappings().first()

    if cached:
        if cached["request_hash"] != req_hash:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={"code": "IDEMPOTENCY_KEY_REUSED"})
        return json.loads(cached["response_json"]) if isinstance(cached["response_json"], str) else cached["response_json"]

    try:
        result = supersede_rel_with_retry(SessionLocal, rel_guid, payload)
        # The idempotency lookup above already opened this session's transaction.
        db.execute(
            text("""
                INSERT INTO idempotency_key (idempotency_key, endpoint, request_hash, response_json, status_code)
                VALUES (:k, :e, :h, CAST(:r AS JSON), :s)
            """),
            {"k": idempotency_key, "e": endpoint, "h": req_hash, "r": json.dumps(result), "s": 200},
        )
        db.commit()
        return result
    except Exception as exc:
        raise _map_domain_error(exc) from exc


@router.get("/impact/cis/{ci_id}")
def get_ci_impact(ci_id: int, as_of: str | None = None, max_depth: int = 5, db: Session = Depends(get_db)):
    return analyze_ci_impact(db, ci_id=ci_id, as_of=as_of, max_depth=max_depth)
