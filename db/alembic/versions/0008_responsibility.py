"""Who answers for each CI, and since when (US-26)."""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE party (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          kind VARCHAR(16) NOT NULL,
          external_key VARCHAR(128) NOT NULL,
          name VARCHAR(200) NOT NULL,
          is_active TINYINT(1) NOT NULL DEFAULT 1,
          created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
          CONSTRAINT uq_party_external_key UNIQUE (external_key),
          CONSTRAINT chk_party_kind CHECK (kind IN ('PERSON', 'TEAM'))
        ) ENGINE=InnoDB
    """)
    op.execute("""
        CREATE TABLE ci_responsibility (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          ci_id BIGINT UNSIGNED NOT NULL,
          role VARCHAR(16) NOT NULL,
          party_id BIGINT UNSIGNED NOT NULL,
          from_date DATETIME(6) NOT NULL,
          thru_date DATETIME(6) NULL,
          open_role VARCHAR(16) AS (IF(thru_date IS NULL, role, NULL)) STORED,
          CONSTRAINT fk_ci_resp_ci FOREIGN KEY (ci_id) REFERENCES ci (id),
          CONSTRAINT fk_ci_resp_party FOREIGN KEY (party_id) REFERENCES party (id),
          CONSTRAINT chk_ci_resp_role CHECK (role IN ('OWNER', 'CUSTODIAN', 'SUPPORT')),
          CONSTRAINT chk_ci_resp_dates CHECK (thru_date IS NULL OR from_date < thru_date),
          CONSTRAINT uq_ci_resp_open UNIQUE (ci_id, open_role),
          INDEX idx_ci_resp_period (ci_id, role, from_date),
          INDEX idx_ci_resp_party (party_id, thru_date)
        ) ENGINE=InnoDB
    """)


def downgrade() -> None:
    op.drop_table("ci_responsibility")
    op.drop_table("party")
