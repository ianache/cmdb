"""Since when, and until when, each edge of the DAG and each anchor is valid (US-39).

A period includes its first instant and not its last. An edge that already exists starts when it was
recorded; an anchor has no known start (NULL), so it also counts for earlier dates, as until now.
"""
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE functionality_edge
          ADD COLUMN from_date DATETIME(6) NULL,
          ADD COLUMN thru_date DATETIME(6) NULL
    """)
    op.execute(
        "UPDATE functionality_edge SET from_date = CONVERT_TZ(created_at, @@session.time_zone, '+00:00')"
    )
    # The default is for the previous version, which does not write this column.
    op.execute("""
        ALTER TABLE functionality_edge
          MODIFY from_date DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
          ADD COLUMN is_open TINYINT(1) AS (IF(thru_date IS NULL, 1, NULL)) STORED,
          ADD CONSTRAINT chk_fe_dates CHECK (thru_date IS NULL OR from_date < thru_date),
          ADD CONSTRAINT uq_fe_open UNIQUE (parent_functionality_id, child_functionality_id, is_open),
          DROP INDEX uq_fe_pair
    """)
    op.execute("""
        CREATE TABLE functionality_anchor (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          functionality_id BIGINT UNSIGNED NOT NULL,
          ci_id BIGINT UNSIGNED NOT NULL,
          from_date DATETIME(6) NULL,
          thru_date DATETIME(6) NULL,
          is_open TINYINT(1) AS (IF(thru_date IS NULL, 1, NULL)) STORED,
          CONSTRAINT fk_fa_functionality FOREIGN KEY (functionality_id) REFERENCES functionality (id),
          CONSTRAINT fk_fa_ci FOREIGN KEY (ci_id) REFERENCES ci (id),
          CONSTRAINT chk_fa_dates CHECK (thru_date IS NULL OR from_date IS NULL OR from_date < thru_date),
          CONSTRAINT uq_fa_open UNIQUE (functionality_id, is_open)
        ) ENGINE=InnoDB
    """)
    op.execute("INSERT INTO functionality_anchor (functionality_id, ci_id) SELECT id, anchor_ci_id FROM functionality")


def downgrade() -> None:
    """Closed edges have no place in the previous schema."""
    op.drop_table("functionality_anchor")
    op.execute("DELETE FROM functionality_edge WHERE thru_date IS NOT NULL")
    op.execute("""
        ALTER TABLE functionality_edge
          ADD CONSTRAINT uq_fe_pair UNIQUE (parent_functionality_id, child_functionality_id),
          DROP CHECK chk_fe_dates,
          DROP INDEX uq_fe_open,
          DROP COLUMN is_open,
          DROP COLUMN from_date,
          DROP COLUMN thru_date
    """)
