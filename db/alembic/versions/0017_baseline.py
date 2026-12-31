"""Snapshots of a set of CIs and their relations (US-40). Rows are never updated or deleted."""
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE baseline (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          code VARCHAR(64) NOT NULL,
          name VARCHAR(200) NOT NULL,
          scope JSON NOT NULL,
          taken_at DATETIME(6) NOT NULL,
          actor VARCHAR(255) COLLATE utf8mb4_0900_bin NOT NULL,
          CONSTRAINT uq_baseline_code UNIQUE (code)
        ) ENGINE=InnoDB
    """)
    op.execute("""
        CREATE TABLE baseline_item (
          baseline_id BIGINT UNSIGNED NOT NULL,
          object_type VARCHAR(8) NOT NULL,
          object_id VARCHAR(64) NOT NULL,
          state_json JSON NOT NULL,
          PRIMARY KEY (baseline_id, object_type, object_id),
          CONSTRAINT fk_bi_baseline FOREIGN KEY (baseline_id) REFERENCES baseline (id),
          CONSTRAINT chk_bi_type CHECK (object_type IN ('ci', 'rel'))
        ) ENGINE=InnoDB
    """)


def downgrade() -> None:
    op.drop_table("baseline_item")
    op.drop_table("baseline")
