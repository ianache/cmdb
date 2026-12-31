"""Where each CI and each of its values comes from, and what does not match (US-36, US-37).

A value with no row in ci_attribute_source was written by hand: the source MANUAL.
"""
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE data_source (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          code VARCHAR(64) NOT NULL,
          name VARCHAR(200) NOT NULL,
          priority INT NOT NULL DEFAULT 100,
          CONSTRAINT uq_data_source_code UNIQUE (code)
        ) ENGINE=InnoDB
    """)
    op.execute("INSERT INTO data_source (code, name) VALUES ('MANUAL', 'Escrito a mano')")
    op.execute("""
        CREATE TABLE source_priority (
          source_id BIGINT UNSIGNED NOT NULL,
          attribute VARCHAR(16) NOT NULL,
          priority INT NOT NULL,
          PRIMARY KEY (source_id, attribute),
          CONSTRAINT fk_sp_source FOREIGN KEY (source_id) REFERENCES data_source (id)
        ) ENGINE=InnoDB
    """)
    op.execute("""
        CREATE TABLE ci_source (
          source_id BIGINT UNSIGNED NOT NULL,
          source_key VARCHAR(128) COLLATE utf8mb4_0900_bin NOT NULL,
          ci_id BIGINT UNSIGNED NOT NULL,
          first_seen_at DATETIME(6) NOT NULL,
          last_seen_at DATETIME(6) NOT NULL,
          PRIMARY KEY (source_id, source_key),
          CONSTRAINT uq_ci_source UNIQUE (ci_id, source_id),
          CONSTRAINT fk_cs_source FOREIGN KEY (source_id) REFERENCES data_source (id),
          CONSTRAINT fk_cs_ci FOREIGN KEY (ci_id) REFERENCES ci (id)
        ) ENGINE=InnoDB
    """)
    op.execute("""
        CREATE TABLE ci_attribute_source (
          ci_id BIGINT UNSIGNED NOT NULL,
          attribute VARCHAR(16) NOT NULL,
          source_id BIGINT UNSIGNED NOT NULL,
          PRIMARY KEY (ci_id, attribute),
          CONSTRAINT fk_cas_ci FOREIGN KEY (ci_id) REFERENCES ci (id),
          CONSTRAINT fk_cas_source FOREIGN KEY (source_id) REFERENCES data_source (id)
        ) ENGINE=InnoDB
    """)
    # source_id is NULL when a person found it while verifying the CI.
    op.execute("""
        CREATE TABLE discrepancy (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          ci_id BIGINT UNSIGNED NOT NULL,
          attribute VARCHAR(16) NOT NULL,
          source_id BIGINT UNSIGNED NULL,
          recorded_value TEXT NULL,
          found_value TEXT NOT NULL,
          opened_at DATETIME(6) NOT NULL,
          resolution VARCHAR(16) NULL,
          note VARCHAR(500) NULL,
          resolved_at DATETIME(6) NULL,
          resolved_by VARCHAR(255) COLLATE utf8mb4_0900_bin NULL,
          CONSTRAINT fk_discrepancy_ci FOREIGN KEY (ci_id) REFERENCES ci (id),
          CONSTRAINT fk_discrepancy_source FOREIGN KEY (source_id) REFERENCES data_source (id),
          CONSTRAINT chk_discrepancy_attribute CHECK
            (attribute IN ('name', 'description', 'environment', 'criticality', 'classification', 'other')),
          CONSTRAINT chk_discrepancy_resolution CHECK (resolution IN ('ACCEPT', 'KEEP', 'FIXED', 'MATCHED')),
          INDEX idx_discrepancy_ci (ci_id, attribute, id),
          INDEX idx_discrepancy_open (resolved_at, id)
        ) ENGINE=InnoDB
    """)


def downgrade() -> None:
    for table in ("discrepancy", "ci_attribute_source", "ci_source", "source_priority", "data_source"):
        op.drop_table(table)
