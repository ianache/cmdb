"""Findings of external tools, such as vulnerabilities. Their state is the one the tool says."""
import json

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.domain.exceptions import LoadRejectedError
from app.schemas import FindingFilters, FindingItem, FindingsInput, utc_now
from app.services import ci_service, provenance_service
from app.services.audit_service import record
from app.services.common import insert, require_row

_SAID = ("title", "severity", "status", "reference", "url")


def _cis_by_key(session: Session, source_id: int, keys: list[str]) -> dict[str, int]:
    """By their key in the source or, if it has none, by their key here."""
    rows = session.execute(
        text(
            "SELECT j.k, s.ci_id AS linked, c.id, c.external_key FROM JSON_TABLE(:keys, '$[*]' COLUMNS"
            " (k VARCHAR(128) CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci PATH '$')) j"
            " LEFT JOIN ci_source s ON s.source_id = :source AND s.source_key = j.k COLLATE utf8mb4_0900_bin"
            " LEFT JOIN ci c ON c.external_key = j.k"
        ),
        {"keys": json.dumps(keys), "source": source_id},
    ).mappings()
    found = {}
    for row in rows:
        if row["linked"]:
            found[row["k"]] = row["linked"]
        elif row["id"] and row["external_key"].casefold() == row["k"].casefold():  # not if it differs in accents
            found[row["k"]] = row["id"]
    return found


def _resolve(session: Session, source_id: int, items: list[FindingItem]) -> dict[tuple[int, str], FindingItem]:
    """The items by CI and key, in the order in which they are written."""
    by_key = _cis_by_key(session, source_id, sorted({item.ci_key for item in items if item.ci_key}))
    known = set(session.execute(
        text("SELECT id FROM ci WHERE id IN :ids").bindparams(bindparam("ids", expanding=True)),
        {"ids": sorted({0, *(item.ci_id for item in items if item.ci_id)})},
    ).scalars())
    found, wrong = {}, []
    for item in items:
        ci_id = by_key.get(item.ci_key) if item.ci_key else item.ci_id if item.ci_id in known else None
        if ci_id is None:
            wrong.append(f"{item.finding_key}: there is no CI {item.ci_key or item.ci_id}")
        elif (ci_id, item.finding_key) in found:
            wrong.append(f"{item.finding_key}: it is twice for ci id={ci_id}")
        else:
            found[ci_id, item.finding_key] = item
    if wrong:
        raise LoadRejectedError(f"Nothing was recorded, {len(wrong)} items are wrong. {'; '.join(wrong[:5])}")
    return dict(sorted(found.items()))


def report(session: Session, source_code: str, payload: FindingsInput) -> dict:
    """All the items or none. What a source no longer reports stays as it was."""
    source = provenance_service.source(session, source_code)
    if source["code"] == provenance_service.MANUAL:  # locking it would block every edit by hand
        raise LoadRejectedError(f"{provenance_service.MANUAL} is what people write by hand; use a source of its own")
    require_row(session, "data_source", source["id"], lock=True)  # one report at a time from each source
    items = _resolve(session, source["id"], payload.items)
    rows = session.execute(
        text("SELECT * FROM finding WHERE source_id = :source AND finding_key IN :keys").bindparams(
            bindparam("keys", expanding=True)
        ),
        {"source": source["id"], "keys": sorted({key for _, key in items})},
    ).mappings()
    stored = {(row["ci_id"], row["finding_key"]): dict(row) for row in rows}
    now, summary = utc_now(), {"created": 0, "updated": 0, "unchanged": 0}
    for (ci_id, key), item in items.items():
        said = {name: value for name in _SAID if (value := getattr(item, name)) is not None}
        before = stored.get((ci_id, key))
        if before is None:
            _create(session, source["id"], ci_id, key, said, now)
            summary["created"] += 1
            continue
        changed = any(before[name] != value for name, value in said.items())
        after = before | said | {"last_reported_at": now}
        after["closed_at"] = None if after["status"] == "OPEN" else before["closed_at"] or now
        assignments = ", ".join(f"{name} = :{name}" for name in (*_SAID, "last_reported_at", "closed_at"))
        session.execute(text(f"UPDATE finding SET {assignments} WHERE id = :id"), after)
        if changed:
            record(session, "update", "finding", before["id"], before, after)
        summary["updated" if changed else "unchanged"] += 1
    record(session, "report_findings", "data_source", source["id"], after=summary)
    return {"source": source["code"], "summary": summary}


def _create(session: Session, source_id: int, ci_id: int, key: str, said: dict, now) -> None:
    fields = {
        "source_id": source_id, "finding_key": key, "ci_id": ci_id, **said, "first_reported_at": now,
        "last_reported_at": now, "closed_at": None if said["status"] == "OPEN" else now,
    }
    new_id = insert(
        session,
        f"INSERT INTO finding ({', '.join(fields)}) VALUES ({', '.join(f':{name}' for name in fields)})", **fields,
    )
    record(session, "create", "finding", new_id, after={"id": new_id} | fields)


def search(session: Session, filters: FindingFilters) -> dict:
    """By ascending id, so the oldest come first."""
    where, values = ["TRUE"], {"limit": filters.limit + 1}
    if filters.open is not None:
        where.append("f.status = 'OPEN'" if filters.open else "f.status <> 'OPEN'")
    if filters.party_id:
        where.append(ci_service.answered_by(filters.responsible_role))
        values |= {"party": filters.party_id, "role": filters.responsible_role}
    for name, condition in (
        ("ci_id", "f.ci_id = :ci_id"), ("severity", "f.severity = :severity"), ("source", "s.code = :source"),
        ("cursor", "f.id > :cursor"),
    ):
        if value := getattr(filters, name):
            where.append(condition)
            values[name] = value
    rows = session.execute(
        text(
            "SELECT f.*, s.code AS source, c.name AS ci_name, c.status AS stage, p.id AS owner_id, p.name AS owner_name"
            " FROM finding f JOIN data_source s ON s.id = f.source_id JOIN ci c ON c.id = f.ci_id"
            " LEFT JOIN ci_responsibility o ON o.ci_id = c.id AND o.open_role = 'OWNER'"
            " LEFT JOIN party p ON p.id = o.party_id"
            f" WHERE {' AND '.join(where)} ORDER BY f.id LIMIT :limit"
        ),
        values,
    ).mappings().all()
    items = [_view(row) for row in rows[:filters.limit]]
    return {"items": items, "next_cursor": items[-1]["id"] if len(rows) > filters.limit else None}


def _view(row) -> dict:
    owner = {"party_id": row["owner_id"], "name": row["owner_name"]} if row["owner_id"] else None
    return {
        **{name: row[name] for name in ("id", "source", "finding_key", *_SAID)},
        "ci": {"id": row["ci_id"], "name": row["ci_name"], "status": row["stage"], "owner": owner},
        **{f"{name}_at": (at := row[f"{name}_at"]) and at.isoformat()
           for name in ("first_reported", "last_reported", "closed")},
    }
