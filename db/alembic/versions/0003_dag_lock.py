"""One row, locked by every edge insert so two writers cannot close a cycle together."""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE TABLE dag_lock (id TINYINT UNSIGNED PRIMARY KEY) ENGINE=InnoDB")
    op.execute("INSERT INTO dag_lock (id) VALUES (1)")


def downgrade() -> None:
    op.drop_table("dag_lock")
