"""Who wrote what, when and why (US-22). Rows are never updated or deleted."""
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE audit_event (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          occurred_at DATETIME(6) NOT NULL,
          actor VARCHAR(255) COLLATE utf8mb4_0900_bin NOT NULL,
          actor_name VARCHAR(255) NULL,
          channel VARCHAR(16) NOT NULL,
          action VARCHAR(64) NOT NULL,
          object_type VARCHAR(64) NOT NULL,
          object_id VARCHAR(64) NOT NULL,
          before_json JSON NULL,
          after_json JSON NULL,
          reason VARCHAR(500) NULL,
          request_id VARCHAR(128) NOT NULL,
          INDEX idx_audit_object (object_type, object_id, id),
          INDEX idx_audit_actor (actor, id),
          INDEX idx_audit_time (occurred_at, id)
        ) ENGINE=InnoDB
    """)


def downgrade() -> None:
    op.drop_table("audit_event")
