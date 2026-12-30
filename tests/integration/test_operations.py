"""Least privilege, configuration and recovery (US-24). Needs the owner account in MIGRATION_DATABASE_URL."""
import gzip
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, ProgrammingError

from app.db import grants
from app.db.session import SessionLocal
from scripts import backup

from .conftest import OWNER

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("statement", [
    "UPDATE audit_event SET actor = 'x' LIMIT 1", "DELETE FROM audit_event LIMIT 1", "TRUNCATE audit_event",
    "DROP TABLE audit_event", "ALTER TABLE audit_event DROP COLUMN actor", "DELETE FROM ci LIMIT 1",
    "REPLACE INTO audit_event SELECT * FROM audit_event LIMIT 1",
])
def test_the_runtime_account_cannot_rewrite_history(statement):
    with SessionLocal() as session, pytest.raises((OperationalError, ProgrammingError), match="denied"):
        session.execute(text(statement))


def test_grants_replace_whatever_the_account_had(owner):
    user = f"t_{uuid4().hex[:12]}"
    owner.execute(text(f"CREATE USER '{user}'@'%' IDENTIFIED BY 'Zz1!{uuid4().hex}'"))
    try:
        # As the MySQL image grants it: with the underscore escaped.
        escaped = OWNER.database.replace("_", "\\_")
        owner.exec_driver_sql(f"GRANT ALL ON `{escaped}`.* TO '{user}'@'%%'")
        owner.exec_driver_sql(f"CREATE ROLE '{user}_r'")
        owner.exec_driver_sql(f"GRANT ALL ON `{OWNER.database}`.* TO '{user}_r'")
        owner.exec_driver_sql(f"GRANT '{user}_r' TO '{user}'@'%%'")
        grants.apply(OWNER, user)
        found = "\n".join(row[0] for row in owner.exec_driver_sql(f"SHOW GRANTS FOR '{user}'@'%%'"))
        assert f"{user}_r" not in found
        assert "ALL PRIVILEGES" not in found and "DELETE" not in found
        assert f"GRANT SELECT, INSERT ON `{OWNER.database}`.`audit_event`" in found
        assert f"GRANT SELECT, INSERT, UPDATE ON `{OWNER.database}`.`ci`" in found
    finally:
        owner.execute(text(f"DROP USER IF EXISTS '{user}'@'%', '{user}_r'@'%'"))


@pytest.mark.parametrize("user", [OWNER.username, "a'b", ""])
def test_grants_refuse_the_owner_and_odd_names(user):
    with pytest.raises(ValueError):
        grants.apply(OWNER, user)


def rows(connection, database):
    tables = connection.execute(
        text("SELECT table_name FROM information_schema.tables WHERE table_schema = :d ORDER BY 1"), {"d": database}
    ).scalars().all()
    return {
        t: sorted(map(repr, connection.exec_driver_sql(f"SELECT * FROM `{database}`.`{t}`").all())) for t in tables
    }


def test_a_backup_restores_into_an_empty_database(owner, api, catalog, tmp_path):
    api.patch(f"/cis/{catalog['cis'][0]}", {"name": "ñandú 🦤"})
    file, target = tmp_path / "copy.sql.gz", f"restore_{uuid4().hex[:12]}"
    backup.dump(OWNER, file)
    assert file.stat().st_mode & 0o077 == 0
    try:
        backup.restore(OWNER, file, target)
        original, restored = rows(owner, OWNER.database), rows(owner, target)
        assert restored == original and original["audit_event"]
        with pytest.raises(backup.BackupError, match="not empty"):
            backup.restore(OWNER, file, target)
    finally:
        owner.exec_driver_sql(f"DROP DATABASE IF EXISTS `{target}`")


def test_a_failed_dump_leaves_no_file(tmp_path):
    with pytest.raises(backup.BackupError):
        backup.dump(OWNER.set(password="wrong"), tmp_path / "copy.sql.gz")
    assert list(tmp_path.iterdir()) == []


def test_a_dump_never_overwrites(tmp_path):
    file = tmp_path / "copy.sql.gz"
    file.write_text("previous")
    with pytest.raises(backup.BackupError, match="exists"):
        backup.dump(OWNER, file)
    assert file.read_text() == "previous"


def test_a_truncated_backup_is_refused_before_touching_the_server(owner, tmp_path):
    whole, target = gzip.compress(b"CREATE TABLE x (id INT);\n" * 1000), f"restore_{uuid4().hex[:12]}"
    for name, content in (("cut", whole[:-20]), ("unfinished", whole), ("plain", b"SELECT 1;")):
        file = tmp_path / name
        file.write_bytes(content)
        with pytest.raises(backup.BackupError, match="complete"):
            backup.restore(OWNER, file, target)
    found = owner.execute(text("SELECT 1 FROM information_schema.schemata WHERE schema_name = :n"), {"n": target})
    assert not found.first()


@pytest.mark.parametrize("missing", ["DATABASE_URL", "OIDC_ISSUER", "OIDC_AUDIENCE"])
def test_the_api_does_not_start_without_its_configuration(missing):
    env = {k: v for k, v in os.environ.items() if k != missing}
    result = subprocess.run(
        [sys.executable, "-c", "import app.main"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60
    )
    assert result.returncode != 0
    assert f"{missing} is not set" in result.stderr


def test_a_local_host_name_still_means_that_port(tmp_path):
    """MySQL clients take `localhost` for the Unix socket and ignore the port."""
    with pytest.raises(backup.BackupError):
        backup.dump(OWNER.set(host="localhost", port=1), tmp_path / "copy.sql.gz")


@pytest.mark.parametrize("command", [
    ["app.db.grants", "no_such_account"], ["scripts.backup", "restore", "{file}", "restore_never"],
])
def test_operator_mistakes_are_one_line(command, tmp_path):
    file = tmp_path / "copy.sql.gz"
    file.write_bytes(gzip.compress(b"-- Dump completed"))
    url = OWNER if "grants" in command[0] else OWNER.set(password="wrong-secret")
    env = os.environ | {"MIGRATION_DATABASE_URL": url.render_as_string(hide_password=False)}
    result = subprocess.run(
        [sys.executable, "-m", *(c.replace("{file}", str(file)) for c in command)],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode != 0 and result.stderr
    assert "Traceback" not in result.stderr and "wrong-secret" not in result.stderr
