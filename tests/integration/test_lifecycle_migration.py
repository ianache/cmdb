"""Revision 0006 converts what it knows and stops at what it does not (US-27)."""
import json
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.schemas import utc_now
from app.services import ci_service

from .conftest import OWNER

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def old(owner):
    """An empty database at the revision of MVP 1."""
    url = OWNER.set(database=f"migration_{uuid4().hex[:12]}")
    owner.exec_driver_sql(f"CREATE DATABASE `{url.database}`")

    def alembic(*arguments):
        env = os.environ | {"MIGRATION_DATABASE_URL": url.render_as_string(hide_password=False)}
        return subprocess.run(
            [sys.executable, "-m", "alembic", *arguments], cwd=ROOT, env=env, capture_output=True, text=True
        )

    assert alembic("upgrade", "0005").returncode == 0
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        connection.execute(text("INSERT INTO ci_type (code, name) VALUES ('T', 't')"))
        yield connection, alembic
    engine.dispose()
    owner.exec_driver_sql(f"DROP DATABASE `{url.database}`")


def add(connection, *stages):
    for stage in stages:
        connection.execute(text(
            "INSERT INTO ci (ci_type_id, external_key, name, status) SELECT id, :s, 'n', :s FROM ci_type"
        ), {"s": stage})


def stages(connection):
    return dict(connection.execute(text("SELECT external_key, status FROM ci")).all())


def test_known_values_are_converted_and_recorded(old):
    connection, alembic = old
    add(connection, "ACTIVE", "Retirado", "in_build")
    done = alembic("upgrade", "head")
    assert done.returncode == 0, done.stderr
    assert stages(connection) == {"ACTIVE": "ACTIVE", "Retirado": "RETIRED", "in_build": "BUILD"}
    events = connection.execute(text("SELECT before_json, after_json FROM audit_event ORDER BY object_id")).all()
    assert [(json.loads(b)["status"], json.loads(a)["status"]) for b, a in events] == [
        ("Retirado", "RETIRED"), ("in_build", "BUILD"),
    ]
    assert connection.execute(text("SELECT COUNT(*) FROM ci WHERE environment IS NOT NULL")).scalar() == 0
    assert alembic("downgrade", "0005").returncode == 0
    assert alembic("upgrade", "head").returncode == 0


def test_unknown_values_stop_it_before_any_change(old):
    connection, alembic = old
    add(connection, "ACTIVO", "En revisión", "INACTIVE")
    stopped = alembic("upgrade", "head")
    assert stopped.returncode != 0 and "Traceback" not in stopped.stderr
    assert "'En revisión': 1" in stopped.stderr and "'INACTIVE': 1" in stopped.stderr
    assert "'ACTIVO'" not in stopped.stderr
    assert stages(connection)["ACTIVO"] == "ACTIVO"
    assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0005"

    assert alembic("-x", "status=INACTIVE:GONE", "upgrade", "head").returncode != 0
    answered = alembic("-x", "status=En revisión:BUILD", "-x", "status=INACTIVE:RETIRED", "upgrade", "head")
    assert answered.returncode == 0, answered.stderr
    assert stages(connection) == {"ACTIVO": "ACTIVE", "En revisión": "BUILD", "INACTIVE": "RETIRED"}


def test_blank_values_can_be_answered(old):
    connection, alembic = old
    add(connection, "Dudoso ", "   ")
    assert "'Dudoso '" in alembic("upgrade", "head").stderr
    answered = alembic("-x", "status=Dudoso :BUILD", "-x", "status=   :RETIRED", "upgrade", "head")
    assert answered.returncode == 0, answered.stderr
    assert stages(connection) == {"Dudoso ": "BUILD", "   ": "RETIRED"}


def test_the_present_needs_no_audit_trail(old):
    connection, alembic = old
    add(connection, "ACTIVE")
    assert alembic("upgrade", "head").returncode == 0
    ci = connection.execute(text("SELECT id FROM ci")).scalar_one()
    with Session(connection) as session:
        assert ci_service.get_ci(session, ci, utc_now() + timedelta(seconds=1))["status"] == "ACTIVE"


def test_the_sql_can_be_reviewed_without_running_it(old):
    _, alembic = old
    assert "chk_ci_status" in alembic("upgrade", "0005:head", "--sql").stdout
