"""Loads CIs from a source. A value only replaces another from a source with the same or less say."""
from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.domain.exceptions import LoadRejectedError
from app.schemas import LoadInput, LoadItem, utc_now
from app.services import ci_service, provenance_service
from app.services.audit_service import record

ATTRIBUTES = ("name", "description", "environment", "criticality", "classification")


class _Rejected(Exception):
    """One item cannot be loaded."""


class _Loader:
    def __init__(self, session: Session, source: dict, items: list[LoadItem]) -> None:
        self.session, self.source, self.now = session, source, utc_now()
        self.types = dict(session.execute(text("SELECT code, id FROM ci_type WHERE is_active = 1")).all())
        self.sources = {s["id"]: s for s in provenance_service.list_sources(session)}
        self.manual = provenance_service.manual_id(session)
        keys = [item.source_key for item in items]
        self.linked = dict(session.execute(
            text("SELECT source_key, ci_id FROM ci_source WHERE source_id = :source AND source_key IN :keys")
            .bindparams(bindparam("keys", expanding=True)),
            {"source": source["id"], "keys": keys},
        ).all())
        # Locked in one go and in order, so two loads of the same CIs wait instead of blocking each other.
        rows = session.execute(
            text("SELECT * FROM ci WHERE id IN :ids OR external_key IN :keys ORDER BY id FOR UPDATE").bindparams(
                bindparam("ids", expanding=True), bindparam("keys", expanding=True)
            ),
            {"ids": [0, *self.linked.values()], "keys": [item.external_key or item.source_key for item in items]},
        ).mappings().all()
        self.cis = {row["id"]: {name: row[name] for name in ci_service.FIELDS} for row in rows}
        self.by_key = {row["external_key"].casefold(): row["id"] for row in rows}
        ids = [0, *self.cis]
        self.taken = dict(session.execute(
            text("SELECT ci_id, source_key FROM ci_source WHERE source_id = :source AND ci_id IN :ids")
            .bindparams(bindparam("ids", expanding=True)),
            {"source": source["id"], "ids": ids},
        ).all())
        self.owners = {
            (ci_id, attribute): owner
            for ci_id, attribute, owner in session.execute(
                text("SELECT ci_id, attribute, source_id FROM ci_attribute_source WHERE ci_id IN :ids")
                .bindparams(bindparam("ids", expanding=True)),
                {"ids": ids},
            )
        }

    def _priority(self, source_id: int, attribute: str) -> int:
        source = self.sources[source_id]
        return source["attribute_priorities"].get(attribute, source["priority"])

    def load(self, item: LoadItem) -> dict:
        type_id = self.types.get(item.ci_type)
        if type_id is None:
            raise _Rejected(f"there is no CI type {item.ci_type}")
        external_key = item.external_key or item.source_key
        ci_id = self.linked.get(item.source_key) or self.by_key.get(external_key.casefold())
        values = {name: value for name in ATTRIBUTES if (value := getattr(item, name))}
        if ci_id is None:
            created = ci_service.insert_ci(
                self.session, {"ci_type_id": type_id, "external_key": external_key} | values, self.source
            )
            self._link(item.source_key, created["id"])
            self.by_key[external_key.casefold()] = created["id"]
            return self._result(item, created["id"], "created", sorted(values), [], created["status"])
        return self._update(item, self.cis[ci_id], type_id, values)

    def _update(self, item: LoadItem, ci: dict, type_id: int, values: dict) -> dict:
        ci_id = ci["id"]
        if ci["ci_type_id"] != type_id:
            raise _Rejected(f"ci id={ci_id} is of another type")
        if (known := self.taken.get(ci_id)) not in (None, item.source_key):
            raise _Rejected(f"ci id={ci_id} is already {known} in this source")
        changes, conflicts = {}, []
        for attribute, value in values.items():
            current = ci[attribute]
            if value == current:
                provenance_service.agree(self.session, ci_id, attribute, self.source["id"])
                continue
            owner = self.owners.get((ci_id, attribute), self.manual)
            own = owner == self.source["id"]
            if not current or own or self._priority(self.source["id"], attribute) < self._priority(owner, attribute):
                changes[attribute] = value
                continue
            found = provenance_service.differ(self.session, ci_id, attribute, current, value, self.source["id"])
            conflicts.append({
                "attribute": attribute, "recorded": current, "recorded_by": self.sources[owner]["code"],
                "found": value, "discrepancy_id": found,
            })
        if changes:
            ci_service.write_ci(self.session, ci, changes, self.source)
        self._link(item.source_key, ci_id)
        return self._result(
            item, ci_id, "updated" if changes else "unchanged", sorted(changes), conflicts, ci["status"]
        )

    def _link(self, source_key: str, ci_id: int) -> None:
        self.session.execute(
            text(
                "INSERT INTO ci_source (source_id, source_key, ci_id, first_seen_at, last_seen_at)"
                " VALUES (:source, :key, :ci, :now, :now) ON DUPLICATE KEY UPDATE last_seen_at = :now"
            ),
            {"source": self.source["id"], "key": source_key, "ci": ci_id, "now": self.now},
        )

    @staticmethod
    def _result(item: LoadItem, ci_id: int, action: str, changed: list, conflicts: list, status: str) -> dict:
        return {
            "source_key": item.source_key, "ci_id": ci_id, "action": action, "changed": changed,
            "conflicts": conflicts, "status": status,
        }


def load(session: Session, source_code: str, payload: LoadInput) -> dict:
    """All the items or none. A rehearsal reports the rejected ones instead of failing."""
    source = provenance_service.source(session, source_code)
    if source["code"] == provenance_service.MANUAL:
        raise LoadRejectedError(f"{provenance_service.MANUAL} is what people write by hand; use a source of its own")
    loader = _Loader(session, source, payload.items)
    results, rejected = [], []
    for item in payload.items:
        try:
            results.append(loader.load(item))
        except _Rejected as exc:
            rejected.append({"source_key": item.source_key, "error": str(exc)})
    if rejected and not payload.dry_run:
        first = "; ".join(f"{r['source_key']}: {r['error']}" for r in rejected[:5])
        raise LoadRejectedError(f"Nothing was loaded, {len(rejected)} items are wrong. {first}")
    summary = {
        action: sum(r["action"] == action for r in results) for action in ("created", "updated", "unchanged")
    } | {"conflicts": sum(len(r["conflicts"]) for r in results), "rejected": len(rejected)}
    record(session, "load", "data_source", source["id"], after=summary)
    if payload.dry_run:  # their ids go away with the rehearsal
        for result in results:
            if result["action"] == "created":
                result["ci_id"] = None
            for conflict in result["conflicts"]:
                conflict["discrepancy_id"] = None
    return {
        "source": source["code"], "dry_run": payload.dry_run, "summary": summary, "items": results,
        "rejected": rejected,
    }


