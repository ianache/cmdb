"""The external change behind each write, and which CIs need one (US-35).

Nothing needs one until the organisation says so in change_policy.
"""
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

ENVIRONMENTS = ("PRODUCTION", "STAGING", "TEST", "DEVELOPMENT")
CRITICALITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW")


def upgrade() -> None:
    op.execute("""
        ALTER TABLE audit_event
          ADD COLUMN change_ref VARCHAR(128) NULL,
          ADD COLUMN emergency TINYINT(1) NOT NULL DEFAULT 0,
          ADD COLUMN emergency_change_id BIGINT UNSIGNED NULL
    """)
    op.execute("CREATE INDEX idx_audit_change ON audit_event (change_ref, id)")
    op.execute("CREATE INDEX idx_audit_emergency ON audit_event (emergency_change_id, id)")
    op.execute("""
        CREATE TABLE change_policy (
          environment VARCHAR(16) NOT NULL,
          criticality VARCHAR(16) NOT NULL,
          required TINYINT(1) NOT NULL DEFAULT 0,
          PRIMARY KEY (environment, criticality)
        ) ENGINE=InnoDB
    """)
    pairs = ", ".join(f"('{e}', '{c}')" for e in ENVIRONMENTS for c in CRITICALITIES)
    op.execute(f"INSERT INTO change_policy (environment, criticality) VALUES {pairs}")
    op.execute("""
        CREATE TABLE emergency_change (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          occurred_at DATETIME(6) NOT NULL,
          actor VARCHAR(255) COLLATE utf8mb4_0900_bin NOT NULL,
          reason VARCHAR(500) NULL,
          request_id VARCHAR(128) NOT NULL,
          change_ref VARCHAR(128) NULL,
          regularized_at DATETIME(6) NULL,
          regularized_by VARCHAR(255) COLLATE utf8mb4_0900_bin NULL,
          INDEX idx_emergency_ref (change_ref, id)
        ) ENGINE=InnoDB
    """)
    op.execute("""
        CREATE TABLE emergency_change_ci (
          emergency_change_id BIGINT UNSIGNED NOT NULL,
          ci_id BIGINT UNSIGNED NOT NULL,
          PRIMARY KEY (emergency_change_id, ci_id),
          CONSTRAINT fk_ecc_emergency FOREIGN KEY (emergency_change_id) REFERENCES emergency_change (id),
          CONSTRAINT fk_ecc_ci FOREIGN KEY (ci_id) REFERENCES ci (id)
        ) ENGINE=InnoDB
    """)


def downgrade() -> None:
    op.drop_table("emergency_change_ci")
    op.drop_table("emergency_change")
    op.drop_table("change_policy")
    op.execute("""
        ALTER TABLE audit_event
          DROP INDEX idx_audit_change, DROP INDEX idx_audit_emergency,
          DROP COLUMN change_ref, DROP COLUMN emergency, DROP COLUMN emergency_change_id
    """)
