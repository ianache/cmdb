"""What each service offers, and with which service level (US-32)."""
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE service_offering (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          service_ci_id BIGINT UNSIGNED NOT NULL,
          code VARCHAR(64) NOT NULL,
          name VARCHAR(200) NOT NULL,
          description TEXT NULL,
          availability_target DECIMAL(6,3) NOT NULL,
          support_hours VARCHAR(200) NOT NULL,
          resolution_minutes INT UNSIGNED NOT NULL,
          status VARCHAR(16) NOT NULL DEFAULT 'DRAFT',
          created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
          CONSTRAINT uq_offering_code UNIQUE (code),
          CONSTRAINT fk_offering_ci FOREIGN KEY (service_ci_id) REFERENCES ci (id),
          CONSTRAINT chk_offering_status CHECK (status IN ('DRAFT', 'PUBLISHED', 'RETIRED')),
          CONSTRAINT chk_offering_availability CHECK (availability_target > 0 AND availability_target <= 100),
          INDEX idx_offering_service (service_ci_id, status)
        ) ENGINE=InnoDB
    """)


def downgrade() -> None:
    op.drop_table("service_offering")
