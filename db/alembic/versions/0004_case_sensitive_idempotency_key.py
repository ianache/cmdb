"""Keys that differ only in case or accents are different keys."""
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE idempotency_key MODIFY idempotency_key VARCHAR(128) COLLATE utf8mb4_0900_bin NOT NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE idempotency_key MODIFY idempotency_key VARCHAR(128) COLLATE utf8mb4_0900_ai_ci NOT NULL")
