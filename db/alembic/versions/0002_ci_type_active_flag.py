"""GET /ci-types lists active types only (AC-03.2)."""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE ci_type ADD COLUMN is_active TINYINT(1) NOT NULL DEFAULT 1 AFTER description")


def downgrade() -> None:
    op.drop_column("ci_type", "is_active")
