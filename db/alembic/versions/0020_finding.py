"""Findings that external tools report on CIs (US-43)."""
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE finding (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          source_id BIGINT UNSIGNED NOT NULL,
          finding_key VARCHAR(128) COLLATE utf8mb4_0900_bin NOT NULL,
          ci_id BIGINT UNSIGNED NOT NULL,
          title VARCHAR(300) NOT NULL,
          severity VARCHAR(16) NOT NULL,
          status VARCHAR(16) NOT NULL,
          reference VARCHAR(128) NULL,
          url VARCHAR(500) NULL,
          first_reported_at DATETIME(6) NOT NULL,
          last_reported_at DATETIME(6) NOT NULL,
          closed_at DATETIME(6) NULL,
          CONSTRAINT fk_finding_source FOREIGN KEY (source_id) REFERENCES data_source (id),
          CONSTRAINT fk_finding_ci FOREIGN KEY (ci_id) REFERENCES ci (id),
          CONSTRAINT chk_finding_severity CHECK (severity IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')),
          CONSTRAINT chk_finding_status CHECK (status IN ('OPEN', 'ACCEPTED', 'FIXED', 'FALSE_POSITIVE')),
          CONSTRAINT uq_finding UNIQUE (source_id, finding_key, ci_id),
          INDEX idx_finding_ci (ci_id, status),
          INDEX idx_finding_status (status, id)
        ) ENGINE=InnoDB
    """)


def downgrade() -> None:
    op.drop_table("finding")
