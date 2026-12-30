"""Which role a change reaches (US-33). Existing types keep both ways until someone says otherwise."""
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE rel_type
          ADD COLUMN impact_direction VARCHAR(16) NOT NULL DEFAULT 'BOTH' AFTER description,
          ADD CONSTRAINT chk_rel_type_direction CHECK (impact_direction IN ('BOTH', 'TO_SLOT_1', 'TO_SLOT_2'))
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE rel_type DROP CHECK chk_rel_type_direction, DROP COLUMN impact_direction")
