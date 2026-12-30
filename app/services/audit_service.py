"""The audit trail. Events are only ever inserted, in the transaction of the write they describe."""
import json
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.context import WriteContext


def _json(value: dict | None) -> str | None:
    if value is None:
        return None
    return json.dumps(value, default=lambda v: v.isoformat() if isinstance(v, datetime) else str(v))


def record(
    session: Session,
    action: str,
    object_type: str,
    object_id: int | str,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    context: WriteContext | None = session.info.get("write_context")
    if context is None:
        raise RuntimeError("Writes need a context: go through idempotent_write")
    session.execute(
        text(
            "INSERT INTO audit_event (occurred_at, actor, actor_name, channel, action, object_type, object_id,"
            " before_json, after_json, reason, request_id) VALUES (UTC_TIMESTAMP(6), :actor, :name, :channel,"
            " :action, :type, :id, :before, :after, :reason, :request_id)"
        ),
        {
            "actor": context.principal.subject, "name": context.principal.name, "channel": context.channel,
            "action": action, "type": object_type, "id": str(object_id), "before": _json(before),
            "after": _json(after), "reason": context.reason, "request_id": context.request_id,
        },
    )
    session.info["audit_events"] = session.info.get("audit_events", 0) + 1


def list_events(
    session: Session,
    *,
    object_type: str | None,
    object_id: str | None,
    actor: str | None,
    since: datetime | None,
    until: datetime | None,
    cursor: int | None,
    limit: int,
) -> dict:
    filters = {
        "object_type = :object_type": object_type, "object_id = :object_id": object_id, "actor = :actor": actor,
        "occurred_at >= :since": since, "occurred_at <= :until": until, "id < :cursor": cursor,
    }
    used = {sql: value for sql, value in filters.items() if value is not None}
    where = " WHERE " + " AND ".join(used) if used else ""
    rows = session.execute(
        text(f"SELECT * FROM audit_event{where} ORDER BY id DESC LIMIT :limit"),
        {sql.rpartition(":")[2]: value for sql, value in used.items()} | {"limit": limit + 1},
    ).mappings().all()
    items = [
        {
            "id": r["id"],
            "occurred_at": r["occurred_at"].isoformat(),
            **{k: r[k] for k in ("actor", "actor_name", "channel", "action", "object_type", "object_id")},
            "before": json.loads(r["before_json"]) if r["before_json"] else None,
            "after": json.loads(r["after_json"]) if r["after_json"] else None,
            "reason": r["reason"],
            "request_id": r["request_id"],
        }
        for r in rows[:limit]
    ]
    return {"items": items, "next_cursor": items[-1]["id"] if len(rows) > limit else None}
