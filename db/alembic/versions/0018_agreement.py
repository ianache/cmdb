"""Suppliers, the agreements with them and the CIs each one covers (US-41)."""
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def _allow_kinds(kinds: str) -> None:
    op.execute(
        f"ALTER TABLE party DROP CHECK chk_party_kind, ADD CONSTRAINT chk_party_kind CHECK (kind IN ({kinds}))"
    )


def upgrade() -> None:
    _allow_kinds("'PERSON', 'TEAM', 'SUPPLIER'")
    op.execute("""
        CREATE TABLE agreement (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          code VARCHAR(64) NOT NULL,
          name VARCHAR(200) NOT NULL,
          supplier_id BIGINT UNSIGNED NOT NULL,
          start_date DATE NOT NULL,
          end_date DATE NULL COMMENT 'Last day it is in force',
          created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
          CONSTRAINT uq_agreement_code UNIQUE (code),
          CONSTRAINT fk_agreement_supplier FOREIGN KEY (supplier_id) REFERENCES party (id),
          CONSTRAINT chk_agreement_dates CHECK (end_date IS NULL OR start_date <= end_date),
          INDEX idx_agreement_end (end_date)
        ) ENGINE=InnoDB
    """)
    op.execute("""
        CREATE TABLE agreement_ci (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          agreement_id BIGINT UNSIGNED NOT NULL,
          ci_id BIGINT UNSIGNED NOT NULL,
          from_date DATETIME(6) NOT NULL,
          thru_date DATETIME(6) NULL,
          is_open TINYINT(1) AS (IF(thru_date IS NULL, 1, NULL)) STORED,
          CONSTRAINT fk_aci_agreement FOREIGN KEY (agreement_id) REFERENCES agreement (id),
          CONSTRAINT fk_aci_ci FOREIGN KEY (ci_id) REFERENCES ci (id),
          CONSTRAINT uq_aci_open UNIQUE (ci_id, agreement_id, is_open)
        ) ENGINE=InnoDB
    """)


def downgrade() -> None:
    """Suppliers stay as teams, which is what the version before this one can hold."""
    op.drop_table("agreement_ci")
    op.drop_table("agreement")
    op.execute("UPDATE party SET kind = 'TEAM' WHERE kind = 'SUPPLIER'")
    _allow_kinds("'PERSON', 'TEAM'")
