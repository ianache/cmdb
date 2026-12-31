"""The service model: its CI types and the relations between them (US-31).

A type with the same code that is already there is kept as it is, with a warning; a CI type is only marked as a
service. Rows that an earlier downgrade left are recognised by their description and completed.
"""
import logging

from alembic import op
from sqlalchemy import text

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

log = logging.getLogger("alembic.runtime.migration")

SERVICES = ("BUSINESS_SERVICE", "TECHNOLOGY_SERVICE")
CI_TYPES = {
    "BUSINESS_SERVICE": ("Servicio de negocio", "Lo que recibe un usuario o cliente"),
    "TECHNOLOGY_SERVICE": ("Servicio de tecnología", "Lo que un equipo técnico presta a otros servicios"),
    "SERVICE_INSTANCE": ("Instancia de servicio", "Un despliegue concreto que presta un servicio"),
    "BUSINESS_APPLICATION": ("Aplicación de negocio", "El producto de software, con independencia de sus despliegues"),
}
# code: (name, description, {slot: (role, CI types)}). A change reaches slot 1.
REL_TYPES = {
    "DELIVERED_BY": ("Prestado por", "Un servicio y la instancia que lo presta", {
        1: ("service", SERVICES), 2: ("instance", ("SERVICE_INSTANCE",)),
    }),
    "INSTANCE_OF": ("Instancia de", "Una instancia y la aplicación que ejecuta", {
        1: ("instance", ("SERVICE_INSTANCE",)), 2: ("application", ("BUSINESS_APPLICATION",)),
    }),
    "SUPPORTED_BY": ("Soportado por", "Una instancia y lo que necesita para funcionar", {
        1: ("dependent", ("SERVICE_INSTANCE",)), 2: ("support", ("TECHNOLOGY_SERVICE",)),
    }),
}


def _in(codes) -> str:
    return ", ".join(f"'{code}'" for code in codes)


def _warn_about_kept() -> None:
    if op.get_context().as_sql:
        return
    for table, ours in (("ci_type", CI_TYPES), ("rel_type", REL_TYPES)):
        for code, description in op.get_bind().execute(text(f"SELECT code, description FROM {table}")):
            if code in ours and description != ours[code][1]:
                log.warning("%s %s already existed and keeps its definition: see docs/servicios.md", table, code)


def upgrade() -> None:
    _warn_about_kept()
    op.execute("ALTER TABLE ci_type ADD COLUMN is_service TINYINT(1) NOT NULL DEFAULT 0 AFTER description")
    for code, (name, description) in CI_TYPES.items():
        op.execute(f"INSERT IGNORE INTO ci_type (code, name, description) VALUES ('{code}', '{name}', '{description}')")
    op.execute(f"UPDATE ci_type SET is_service = 1 WHERE code IN ({_in(SERVICES)})")
    for code, (name, description, roles) in REL_TYPES.items():
        op.execute(
            "INSERT IGNORE INTO rel_type (code, name, description, impact_direction)"
            f" VALUES ('{code}', '{name}', '{description}', 'TO_SLOT_1')"
        )
        op.execute(
            "UPDATE rel_type SET impact_direction = 'TO_SLOT_1'"
            f" WHERE code = '{code}' AND description = '{description}'"
        )
        for slot, (role, types) in roles.items():
            op.execute(
                "INSERT IGNORE INTO rel_role_type (rel_type_id, role_slot, name, description)"
                f" SELECT id, {slot}, '{role}', '{role}' FROM rel_type WHERE code = '{code}'"
            )
            op.execute(f"""
                INSERT IGNORE INTO rel_role_allowed_type (rel_role_type_id, ci_type_id)
                SELECT rrt.id, c.id
                FROM rel_role_type rrt
                JOIN rel_type t ON t.id = rrt.rel_type_id AND t.code = '{code}' AND t.description = '{description}'
                JOIN ci_type c ON c.code IN ({_in(types)})
                WHERE rrt.role_slot = {slot}
            """)


def downgrade() -> None:
    """Leaves the catalogue rows: CIs and relations may use them."""
    op.drop_column("ci_type", "is_service")
