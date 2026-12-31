"""A role admits several CI types (US-30).

rel_role_type.allowed_ci_type_id is no longer written. It stays, nullable, because the previous version writes it
while it still runs. The revision that drops it must first copy its values to rel_role_allowed_type again.
"""
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE rel_role_allowed_type (
          rel_role_type_id BIGINT UNSIGNED NOT NULL,
          ci_type_id BIGINT UNSIGNED NOT NULL,
          PRIMARY KEY (rel_role_type_id, ci_type_id),
          CONSTRAINT fk_rrat_role_type FOREIGN KEY (rel_role_type_id) REFERENCES rel_role_type (id),
          CONSTRAINT fk_rrat_ci_type FOREIGN KEY (ci_type_id) REFERENCES ci_type (id)
        ) ENGINE=InnoDB
    """)
    op.execute("""
        INSERT INTO rel_role_allowed_type (rel_role_type_id, ci_type_id)
        SELECT id, allowed_ci_type_id FROM rel_role_type
    """)
    op.execute("ALTER TABLE rel_role_type MODIFY allowed_ci_type_id BIGINT UNSIGNED NULL")


def downgrade() -> None:
    op.execute("""
        UPDATE rel_role_type SET allowed_ci_type_id =
          (SELECT MIN(a.ci_type_id) FROM rel_role_allowed_type a WHERE a.rel_role_type_id = rel_role_type.id)
        WHERE allowed_ci_type_id IS NULL
    """)
    op.execute("ALTER TABLE rel_role_type MODIFY allowed_ci_type_id BIGINT UNSIGNED NOT NULL")
    op.drop_table("rel_role_allowed_type")
