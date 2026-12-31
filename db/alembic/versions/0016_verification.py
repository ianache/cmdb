"""When each CI was last checked against reality, and how often it must be (US-38)."""
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE verification_policy (
          criticality VARCHAR(16) NOT NULL PRIMARY KEY,
          days INT NOT NULL,
          CONSTRAINT chk_vp_days CHECK (days > 0)
        ) ENGINE=InnoDB
    """)
    op.execute("""
        INSERT INTO verification_policy (criticality, days)
        VALUES ('CRITICAL', 30), ('HIGH', 90), ('MEDIUM', 180), ('LOW', 365)
    """)
    op.execute("""
        CREATE TABLE ci_verification (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          ci_id BIGINT UNSIGNED NOT NULL,
          verified_at DATETIME(6) NOT NULL,
          actor VARCHAR(255) COLLATE utf8mb4_0900_bin NOT NULL,
          actor_name VARCHAR(255) NULL,
          result VARCHAR(16) NOT NULL,
          note VARCHAR(500) NULL,
          CONSTRAINT fk_cv_ci FOREIGN KEY (ci_id) REFERENCES ci (id),
          CONSTRAINT chk_cv_result CHECK (result IN ('MATCH', 'MISMATCH')),
          INDEX idx_cv_ci (ci_id, verified_at)
        ) ENGINE=InnoDB
    """)


def downgrade() -> None:
    op.drop_table("ci_verification")
    op.drop_table("verification_policy")
