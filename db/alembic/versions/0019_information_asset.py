"""Information assets are CIs, and a relation says which CIs handle them (US-42).

A type with the same code that is already there is kept as it is, with a warning.
"""
import logging

from alembic import op
from sqlalchemy import text

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

log = logging.getLogger("alembic.runtime.migration")

ASSET = ("INFORMATION_ASSET", "Activo de información", "Un conjunto de datos con su clasificación")
HANDLES = ("HANDLES_DATA", "Trata datos", "Un CI y los datos que guarda, procesa o transmite")
OURS = f"t.code = '{HANDLES[0]}' AND t.description = '{HANDLES[2]}'"


def _warn_about_kept() -> None:
    if op.get_context().as_sql:
        return
    for table, (code, _, description) in (("ci_type", ASSET), ("rel_type", HANDLES)):
        kept = text(f"SELECT 1 FROM {table} WHERE code = :code AND NOT description <=> :description")
        if op.get_bind().execute(kept, {"code": code, "description": description}).first():
            log.warning("%s %s already existed and keeps its definition: see docs/riesgo-y-calidad.md", table, code)


def upgrade() -> None:
    _warn_about_kept()
    op.execute(
        "ALTER TABLE rel_type ADD COLUMN handles_data TINYINT(1) NOT NULL DEFAULT 0"
        " COMMENT 'Role 1 handles the data in role 2'"
    )
    op.execute("INSERT IGNORE INTO ci_type (code, name, description) VALUES ('{}', '{}', '{}')".format(*ASSET))
    op.execute(
        "INSERT IGNORE INTO rel_type (code, name, description, impact_direction)"
        " VALUES ('{}', '{}', '{}', 'TO_SLOT_2')".format(*HANDLES)
    )
    op.execute(f"UPDATE rel_type t SET t.handles_data = 1 WHERE {OURS}")
    for slot, role, types in ((1, "handler", "c.code <> :asset"), (2, "data", "c.code = :asset")):
        op.execute(
            "INSERT IGNORE INTO rel_role_type (rel_type_id, role_slot, name, description)"
            f" SELECT t.id, {slot}, '{role}', '{role}' FROM rel_type t WHERE {OURS}"
        )
        op.execute(f"""
            INSERT IGNORE INTO rel_role_allowed_type (rel_role_type_id, ci_type_id)
            SELECT r.id, c.id
            FROM rel_role_type r
            JOIN rel_type t ON t.id = r.rel_type_id AND {OURS}
            JOIN ci_type c ON {types.replace(':asset', repr(ASSET[0]))}
            WHERE r.role_slot = {slot}
        """)


def downgrade() -> None:
    """Leaves the catalogue rows: CIs and relations may use them."""
    op.drop_column("rel_type", "handles_data")
