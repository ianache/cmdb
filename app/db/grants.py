"""Gives the runtime account only what the services use: `python -m app.db.grants <account>`.

Run it with the owner account after every migration. The audit trail can be read and added to, never
changed; a table nobody granted is not reachable.
"""
import re
import sys

from sqlalchemy import URL, create_engine, make_url, text
from sqlalchemy.exc import ArgumentError, DBAPIError

from app.config import ConfigError, required

READ_ONLY = {"alembic_version"}
APPEND_ONLY = {"audit_event", "baseline", "baseline_item", "ci_verification"}


def _privileges(table: str) -> str:
    if table in READ_ONLY:
        return "SELECT"
    return "SELECT, INSERT" if table in APPEND_ONLY else "SELECT, INSERT, UPDATE"


def apply(owner: URL, user: str, host: str = "%") -> None:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", user) or not re.fullmatch(r"[A-Za-z0-9_.%:-]{1,255}", host):
        raise ValueError(f"Not a valid account name: {user}@{host}")
    if user == owner.username:
        raise ValueError(f"{user} is the owner account; the application needs one of its own")
    engine = create_engine(owner, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as connection:
            tables = connection.execute(text(
                "SELECT table_name FROM information_schema.tables"
                " WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE' ORDER BY 1"
            )).scalars().all()
            if not APPEND_ONLY <= set(tables):
                raise ValueError("The schema is not up to date: run `alembic upgrade head` first")
            account = f"'{user}'@'{host}'"
            # Everything, because a grant on the whole database would outweigh the ones below.
            connection.exec_driver_sql(f"REVOKE ALL PRIVILEGES, GRANT OPTION FROM {account}".replace("%", "%%"), ())
            roles = connection.execute(
                text("SELECT from_user, from_host FROM mysql.role_edges WHERE to_user = :u AND to_host = :h"),
                {"u": user, "h": host},
            ).all()
            for role, role_host in roles:
                sql = f"REVOKE `{role}`@`{role_host}` FROM {account}"
                connection.exec_driver_sql(sql.replace("%", "%%"), ())
            for table in tables:
                sql = f"GRANT {_privileges(table)} ON `{owner.database}`.`{table}` TO {account}"
                connection.exec_driver_sql(sql.replace("%", "%%"), ())
    finally:
        engine.dispose()


def main() -> None:
    if len(sys.argv) not in (2, 3):
        sys.exit("Usage: python -m app.db.grants <account> [host, by default %]")
    try:
        apply(make_url(required("MIGRATION_DATABASE_URL")), *sys.argv[1:])
    except DBAPIError as exc:
        sys.exit(f"MySQL: {exc.orig}")
    except (ArgumentError, ConfigError, ValueError) as exc:
        sys.exit(str(exc))
    print(f"{sys.argv[1]} can read and write, and only add to the audit trail.")


if __name__ == "__main__":
    main()
