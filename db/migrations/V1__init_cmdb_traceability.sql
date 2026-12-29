CREATE DATABASE IF NOT EXISTS cmdb_traceability
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;
USE cmdb_traceability;

CREATE TABLE ci_type (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  code VARCHAR(64) NOT NULL,
  name VARCHAR(120) NOT NULL,
  description VARCHAR(500) NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  CONSTRAINT uq_ci_type_code UNIQUE (code)
) ENGINE=InnoDB;

CREATE TABLE ci (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  ci_type_id BIGINT UNSIGNED NOT NULL,
  external_key VARCHAR(128) NOT NULL,
  name VARCHAR(200) NOT NULL,
  status VARCHAR(32) NOT NULL DEFAULT 'ACTIVE',
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  CONSTRAINT uq_ci_external_key UNIQUE (external_key),
  CONSTRAINT fk_ci_ci_type FOREIGN KEY (ci_type_id) REFERENCES ci_type (id),
  INDEX idx_ci_type_status (ci_type_id, status)
) ENGINE=InnoDB;

CREATE TABLE rel_type (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  code VARCHAR(64) NOT NULL,
  name VARCHAR(120) NOT NULL,
  description VARCHAR(500) NOT NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  CONSTRAINT uq_rel_type_code UNIQUE (code)
) ENGINE=InnoDB;

CREATE TABLE rel_role_type (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  rel_type_id BIGINT UNSIGNED NOT NULL,
  allowed_ci_type_id BIGINT UNSIGNED NOT NULL,
  role_slot TINYINT UNSIGNED NOT NULL,
  name VARCHAR(120) NOT NULL,
  description VARCHAR(500) NOT NULL,
  CONSTRAINT fk_rrt_rel_type FOREIGN KEY (rel_type_id) REFERENCES rel_type (id),
  CONSTRAINT fk_rrt_ci_type FOREIGN KEY (allowed_ci_type_id) REFERENCES ci_type (id),
  CONSTRAINT chk_rrt_slot CHECK (role_slot IN (1, 2)),
  CONSTRAINT uq_rrt_rel_slot UNIQUE (rel_type_id, role_slot),
  CONSTRAINT uq_rrt_id_rel UNIQUE (id, rel_type_id)
) ENGINE=InnoDB;

CREATE TABLE rel (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  guid CHAR(36) NOT NULL,
  rel_type_id BIGINT UNSIGNED NOT NULL,
  from_date DATETIME(6) NOT NULL,
  thru_date DATETIME(6) NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  CONSTRAINT uq_rel_guid UNIQUE (guid),
  CONSTRAINT fk_rel_rel_type FOREIGN KEY (rel_type_id) REFERENCES rel_type (id),
  CONSTRAINT chk_rel_dates CHECK (thru_date IS NULL OR from_date <= thru_date),
  INDEX idx_rel_type_dates (rel_type_id, from_date, thru_date)
) ENGINE=InnoDB;

CREATE TABLE rel_role (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  rel_id BIGINT UNSIGNED NOT NULL,
  rel_type_id BIGINT UNSIGNED NOT NULL,
  rel_role_type_id BIGINT UNSIGNED NOT NULL,
  ci_id BIGINT UNSIGNED NOT NULL,
  role_slot TINYINT UNSIGNED NOT NULL,
  CONSTRAINT fk_rr_rel FOREIGN KEY (rel_id) REFERENCES rel (id) ON DELETE CASCADE,
  CONSTRAINT fk_rr_rel_type FOREIGN KEY (rel_type_id) REFERENCES rel_type (id),
  CONSTRAINT fk_rr_rrt FOREIGN KEY (rel_role_type_id, rel_type_id)
    REFERENCES rel_role_type (id, rel_type_id),
  CONSTRAINT fk_rr_ci FOREIGN KEY (ci_id) REFERENCES ci (id),
  CONSTRAINT chk_rr_slot CHECK (role_slot IN (1, 2)),
  CONSTRAINT uq_rel_role_slot UNIQUE (rel_id, role_slot),
  CONSTRAINT uq_rel_role_ci UNIQUE (rel_id, ci_id),
  INDEX idx_rr_ci_rel (ci_id, rel_id)
) ENGINE=InnoDB;

CREATE TABLE functionality (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  code VARCHAR(64) NOT NULL,
  name VARCHAR(200) NOT NULL,
  description TEXT NULL,
  anchor_ci_id BIGINT UNSIGNED NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  CONSTRAINT uq_func_code UNIQUE (code),
  CONSTRAINT fk_func_anchor_ci FOREIGN KEY (anchor_ci_id) REFERENCES ci (id),
  INDEX idx_func_anchor_ci (anchor_ci_id)
) ENGINE=InnoDB;

CREATE TABLE functionality_edge (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  parent_functionality_id BIGINT UNSIGNED NOT NULL,
  child_functionality_id BIGINT UNSIGNED NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  CONSTRAINT fk_fe_parent FOREIGN KEY (parent_functionality_id) REFERENCES functionality (id),
  CONSTRAINT fk_fe_child FOREIGN KEY (child_functionality_id) REFERENCES functionality (id),
  CONSTRAINT chk_fe_no_self_loop CHECK (parent_functionality_id <> child_functionality_id),
  CONSTRAINT uq_fe_pair UNIQUE (parent_functionality_id, child_functionality_id),
  INDEX idx_fe_child (child_functionality_id)
) ENGINE=InnoDB;

-- One row, locked by every edge insert so two writers cannot close a cycle together.
CREATE TABLE dag_lock (
  id TINYINT UNSIGNED PRIMARY KEY
) ENGINE=InnoDB;
INSERT INTO dag_lock (id) VALUES (1);

CREATE TABLE epic (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  external_key VARCHAR(64) NOT NULL,
  title VARCHAR(255) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  CONSTRAINT uq_epic_key UNIQUE (external_key)
) ENGINE=InnoDB;

CREATE TABLE user_story (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  epic_id BIGINT UNSIGNED NULL,
  functionality_id BIGINT UNSIGNED NOT NULL,
  external_key VARCHAR(64) NOT NULL,
  title VARCHAR(255) NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  CONSTRAINT uq_us_key UNIQUE (external_key),
  CONSTRAINT fk_us_epic FOREIGN KEY (epic_id) REFERENCES epic (id),
  CONSTRAINT fk_us_func FOREIGN KEY (functionality_id) REFERENCES functionality (id),
  INDEX idx_us_func (functionality_id)
) ENGINE=InnoDB;

CREATE TABLE acceptance_criteria (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_story_id BIGINT UNSIGNED NOT NULL,
  code VARCHAR(64) NOT NULL,
  description TEXT NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  CONSTRAINT fk_ac_us FOREIGN KEY (user_story_id) REFERENCES user_story (id) ON DELETE CASCADE,
  INDEX idx_ac_us (user_story_id)
) ENGINE=InnoDB;

CREATE TABLE test_case (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  functionality_id BIGINT UNSIGNED NOT NULL,
  code VARCHAR(64) NOT NULL,
  title VARCHAR(255) NOT NULL,
  steps_ref VARCHAR(500) NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  CONSTRAINT uq_tc_code UNIQUE (code),
  CONSTRAINT fk_tc_func FOREIGN KEY (functionality_id) REFERENCES functionality (id),
  INDEX idx_tc_func (functionality_id)
) ENGINE=InnoDB;

CREATE TABLE test_case_ac_trace (
  test_case_id BIGINT UNSIGNED NOT NULL,
  acceptance_criteria_id BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (test_case_id, acceptance_criteria_id),
  CONSTRAINT fk_tcat_tc FOREIGN KEY (test_case_id) REFERENCES test_case (id) ON DELETE CASCADE,
  CONSTRAINT fk_tcat_ac FOREIGN KEY (acceptance_criteria_id) REFERENCES acceptance_criteria (id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE idempotency_key (
  idempotency_key VARCHAR(128) COLLATE utf8mb4_0900_bin NOT NULL,
  endpoint VARCHAR(128) NOT NULL,
  request_hash CHAR(64) NOT NULL,
  response_json JSON NOT NULL,
  status_code SMALLINT UNSIGNED NOT NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (idempotency_key, endpoint)
) ENGINE=InnoDB;
