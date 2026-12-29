"""Initial schema, as first published in db/migrations/V1."""
from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA = Path(__file__).resolve().parents[2] / "migrations" / "V1__init_cmdb_traceability.sql"
TABLES = [
    "ci_type",
    "ci",
    "rel_type",
    "rel_role_type",
    "rel",
    "rel_role",
    "functionality",
    "functionality_edge",
    "epic",
    "user_story",
    "acceptance_criteria",
    "test_case",
    "test_case_ac_trace",
    "idempotency_key",
]


def upgrade() -> None:
    sql = SCHEMA.read_text(encoding="utf-8")
    for statement in sql.split(";"):
        # The database and its collation already exist; DATABASE_URL chooses it.
        if statement.strip() and not statement.lstrip().startswith(("CREATE DATABASE", "USE ")):
            op.execute(statement)


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
