"""Single entry point for writes: one transaction, audit, lock retries and idempotency."""
import hashlib
import json
import time
from collections.abc import Callable

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.domain.context import WriteContext
from app.domain.exceptions import (
    ConcurrencyDeadlockError,
    DuplicateKeyError,
    IdempotencyKeyReusedError,
)

LOCK_ERRNOS = {1205, 1213}  # lock wait timeout, deadlock
DUPLICATE_ERRNO = 1062
MAX_ATTEMPTS = 3

Operation = Callable[[Session], dict]


def _errno(exc) -> int | None:
    args = getattr(exc.orig, "args", None)
    return args[0] if args else None


def payload_hash(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def run_write(operation: Operation, session_factory=SessionLocal, max_attempts: int = MAX_ATTEMPTS) -> dict:
    for attempt in range(1, max_attempts + 1):
        try:
            with session_factory() as session, session.begin():
                return operation(session)
        except IntegrityError as exc:
            if _errno(exc) == DUPLICATE_ERRNO:
                raise DuplicateKeyError("A record with the same unique key already exists") from exc
            raise
        except OperationalError as exc:
            if _errno(exc) not in LOCK_ERRNOS:
                raise
            if attempt == max_attempts:
                raise ConcurrencyDeadlockError("Lock contention, retry the request") from exc
            time.sleep(0.05 * 2 ** (attempt - 1))


class _Rehearsal(Exception):
    """Carries the result of a rehearsal out of the transaction, which rolls back."""


def rehearse(operation: Operation, *, context: WriteContext) -> dict:
    """Run `operation` for real and undo it, to tell what it would do."""

    def undone(session: Session) -> dict:
        session.info["write_context"] = context
        raise _Rehearsal(operation(session))

    try:
        return run_write(undone)
    except _Rehearsal as done:
        return done.args[0]


def idempotent_write(
    operation: Operation,
    *,
    context: WriteContext,
    key: str | None,
    endpoint: str,
    payload: dict,
    status_code: int = 201,
) -> dict:
    """Run `operation` once per (key, endpoint); repeats get the stored response."""

    def audited(session: Session) -> dict:
        session.info["write_context"] = context
        result = operation(session)
        if not session.info.get("audit_events"):
            raise RuntimeError(f"{endpoint} wrote without leaving an audit event")
        return result

    if key is None:
        return run_write(audited)
    # The actor is part of the request, so nobody gets the answer to someone else's.
    request_hash = payload_hash({"actor": context.principal.subject, "payload": payload})
    ids = {"k": key, "e": endpoint}

    def guarded(session: Session) -> dict:
        # Reserving the key first makes a concurrent request with the same key wait for this one.
        reserved = session.execute(
            text(
                "INSERT IGNORE INTO idempotency_key (idempotency_key, endpoint, request_hash, response_json,"
                " status_code) VALUES (:k, :e, :h, CAST('null' AS JSON), :s)"
            ),
            ids | {"h": request_hash, "s": status_code},
        ).rowcount
        if not reserved:
            cached = session.execute(
                text(
                    "SELECT request_hash, response_json FROM idempotency_key"
                    " WHERE idempotency_key = :k AND endpoint = :e"
                ),
                ids,
            ).mappings().one()
            if cached["request_hash"] != request_hash:
                raise IdempotencyKeyReusedError("Idempotency-Key was already used with a different payload")
            stored = cached["response_json"]
            return json.loads(stored) if isinstance(stored, str) else stored

        result = audited(session)
        session.execute(
            text(
                "UPDATE idempotency_key SET response_json = CAST(:r AS JSON)"
                " WHERE idempotency_key = :k AND endpoint = :e"
            ),
            ids | {"r": json.dumps(result)},
        )
        return result

    return run_write(guarded)
