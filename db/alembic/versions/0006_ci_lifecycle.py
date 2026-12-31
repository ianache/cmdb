"""Life cycle stages instead of free text in ci.status (US-27).

Stops before changing anything if it finds a value it does not know, and lists them. Say what each
one means and run it again:  alembic -x status=IN_REVIEW:BUILD -x status=OLD:RETIRED upgrade head
"""
from alembic import context, op
from sqlalchemy import text

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

STAGES = ("PLANNED", "BUILD", "ACTIVE", "MAINTENANCE", "RETIRED")
KNOWN = {stage: stage for stage in STAGES} | {
    "PLANIFICADO": "PLANNED",
    "IN_BUILD": "BUILD",
    "ACTIVO": "ACTIVE",
    "MANTENIMIENTO": "MAINTENANCE",
    "RETIRADO": "RETIRED",
}


def _answers() -> dict[str, str]:
    answers = {}
    for argument in context.get_x_argument():
        name, _, value = argument.partition("=")
        if name != "status":
            continue
        old, colon, stage = value.rpartition(":")
        if not colon or stage not in STAGES:
            raise SystemExit(f"-x {argument}: use status=VALUE:STAGE, with a stage of {', '.join(STAGES)}")
        answers[old.strip().casefold()] = stage
    return answers


def upgrade() -> None:
    if not context.is_offline_mode():
        _convert(op.get_bind())
    op.execute("ALTER TABLE ci ALTER COLUMN status SET DEFAULT 'PLANNED'")
    stages = ", ".join(f"'{stage}'" for stage in STAGES)
    op.execute(f"ALTER TABLE ci ADD CONSTRAINT chk_ci_status CHECK (status IN ({stages}))")


def _convert(connection) -> None:
    stages = {value.casefold(): stage for value, stage in KNOWN.items()} | _answers()
    found = connection.execute(text(
        "SELECT status COLLATE utf8mb4_0900_bin AS status, COUNT(*) AS n FROM ci GROUP BY 1 ORDER BY 1"
    )).all()
    unknown = [f"  {status!r}: {n}" for status, n in found if status.strip().casefold() not in stages]
    if unknown:
        raise SystemExit("ci.status has values with no known stage. Nothing was changed.\n" + "\n".join(unknown)
                         + "\nSay what each one means: alembic -x status=VALUE:STAGE upgrade head")
    changes = {status: stages[status.strip().casefold()] for status, _ in found}
    for old, new in changes.items():
        if old == new:
            continue
        parameters = {"old": old, "new": new}
        connection.execute(text("""
            INSERT INTO audit_event (occurred_at, actor, actor_name, channel, action, object_type, object_id,
                                     before_json, after_json, reason, request_id)
            SELECT UTC_TIMESTAMP(6), 'migration:0006', 'Alembic', 'MIGRATION', 'update', 'ci', id,
                   JSON_OBJECT('id', id, 'ci_type_id', ci_type_id, 'external_key', external_key, 'name', name,
                               'status', status),
                   JSON_OBJECT('id', id, 'ci_type_id', ci_type_id, 'external_key', external_key, 'name', name,
                               'status', :new),
                   'Free text status converted to a life cycle stage', 'migration-0006'
            FROM ci WHERE status COLLATE utf8mb4_0900_bin = :old FOR UPDATE
        """), parameters)
        connection.execute(
            text("UPDATE ci SET status = :new WHERE status COLLATE utf8mb4_0900_bin = :old"), parameters
        )


def downgrade() -> None:
    op.execute("ALTER TABLE ci DROP CHECK chk_ci_status")
    op.execute("ALTER TABLE ci ALTER COLUMN status SET DEFAULT 'ACTIVE'")
