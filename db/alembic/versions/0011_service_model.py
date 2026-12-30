"""The service model: its CI types and the relations between them (US-31).

A type with the same code that is already there is kept as it is; a CI type is only marked as a service.
"""
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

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


def upgrade() -> None:
    op.execute("ALTER TABLE ci_type ADD COLUMN is_service TINYINT(1) NOT NULL DEFAULT 0 AFTER description")
    for code, (name, description) in CI_TYPES.items():
        op.execute(f"INSERT IGNORE INTO ci_type (code, name, description) VALUES ('{code}', '{name}', '{description}')")
    op.execute(f"UPDATE ci_type SET is_service = 1 WHERE code IN ({_in(SERVICES)})")
    for code, (name, description, roles) in REL_TYPES.items():
        op.execute(
            "INSERT IGNORE INTO rel_type (code, name, description, impact_direction)"
            f" VALUES ('{code}', '{name}', '{description}', 'TO_SLOT_1')"
        )
        for slot, (role, types) in roles.items():
            op.execute(
                "INSERT IGNORE INTO rel_role_type (rel_type_id, role_slot, name, description)"
                f" SELECT id, {slot}, '{role}', '{role}' FROM rel_type WHERE code = '{code}'"
            )
            # Only roles without types: the ones just created.
            op.execute(f"""
                INSERT INTO rel_role_allowed_type (rel_role_type_id, ci_type_id)
                SELECT rrt.id, c.id
                FROM rel_role_type rrt
                JOIN rel_type t ON t.id = rrt.rel_type_id AND t.code = '{code}'
                JOIN ci_type c ON c.code IN ({_in(types)})
                LEFT JOIN rel_role_allowed_type a ON a.rel_role_type_id = rrt.id
                WHERE rrt.role_slot = {slot} AND a.ci_type_id IS NULL
            """)


def downgrade() -> None:
    """Leaves the catalogue rows: CIs and relations may use them."""
    op.drop_column("ci_type", "is_service")
