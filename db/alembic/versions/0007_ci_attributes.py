"""What a CI is (US-25). Existing CIs keep NULL, which means nobody has said yet."""
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE ci
          ADD COLUMN description TEXT NULL AFTER status,
          ADD COLUMN environment VARCHAR(16) NULL AFTER description,
          ADD COLUMN criticality VARCHAR(16) NULL AFTER environment,
          ADD COLUMN classification VARCHAR(16) NULL AFTER criticality,
          ADD CONSTRAINT chk_ci_environment
            CHECK (environment IN ('PRODUCTION', 'STAGING', 'TEST', 'DEVELOPMENT')),
          ADD CONSTRAINT chk_ci_criticality CHECK (criticality IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')),
          ADD CONSTRAINT chk_ci_classification
            CHECK (classification IN ('PUBLIC', 'INTERNAL', 'CONFIDENTIAL', 'RESTRICTED'))
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE ci
          DROP CHECK chk_ci_environment, DROP CHECK chk_ci_criticality, DROP CHECK chk_ci_classification,
          DROP COLUMN description, DROP COLUMN environment, DROP COLUMN criticality, DROP COLUMN classification
    """)
