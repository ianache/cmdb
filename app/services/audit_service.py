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
            " before_json, after_json, reason, request_id, change_ref, emergency,"
            " emergency_change_id)"
            " VALUES (UTC_TIMESTAMP(6), :actor, :name, :channel, :action,"
            " :type, :id, :before, :after, :reason, :request_id, :change_ref, :emergency,"
            " :emergency_change_id)"
        ),
        {
            "actor": context.principal.subject, "name": context.principal.name, "channel": context.channel,
            "action": action, "type": object_type, "id": str(object_id), "before": _json(before),
            "after": _json(after), "reason": context.reason, "request_id": context.request_id,
            "change_ref": context.change_ref, "emergency": context.emergency,
            "emergency_change_id": session.info.get("emergency_change"),
        },
    )
    session.info["audit_events"] = session.info.get("audit_events", 0) + 1


def list_events(
    session: Session,
    *,
    object_type: str | None,
    object_id: str | None,
    actor: str | None,
    change_ref: str | None,
    since: datetime | None,
    until: datetime | None,
    cursor: int | None,
    limit: int,
) -> dict:
    filters = {
        "object_type": ("object_type = :object_type", object_type),
        "object_id": ("object_id = :object_id", object_id),
        "actor": ("actor = :actor", actor),
        # Also what was done in an emergency that got this reference later.
        "change_ref": (
            "(change_ref = :change_ref OR emergency_change_id IN"
            " (SELECT id FROM emergency_change WHERE change_ref = :change_ref))", change_ref,
        ),
        "since": ("occurred_at >= :since", since),
        "until": ("occurred_at <= :until", until),
        "cursor": ("id < :cursor", cursor),
    }
    used = {name: condition for name, condition in filters.items() if condition[1] is not None}
    where = " WHERE " + " AND ".join(sql for sql, _ in used.values()) if used else ""
    rows = session.execute(
        text(f"SELECT * FROM audit_event{where} ORDER BY id DESC LIMIT :limit"),
        {name: value for name, (_, value) in used.items()} | {"limit": limit + 1},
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
            "change_ref": r["change_ref"],
            "emergency": bool(r["emergency"]),
        }
        for r in rows[:limit]
    ]
    return {"items": items, "next_cursor": items[-1]["id"] if len(rows) > limit else None}
