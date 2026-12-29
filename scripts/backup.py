"""Backs up the database and restores it into an empty one. Needs the MySQL 8.0 client.

    python -m scripts.backup dump copia.sql.gz
    python -m scripts.backup restore copia.sql.gz cmdb_restaurada

Uses the owner account in MIGRATION_DATABASE_URL.
"""
import argparse
import gzip
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

from sqlalchemy import URL, create_engine, make_url, text
from sqlalchemy.exc import ArgumentError, DBAPIError

from app.config import ConfigError, required

COMPLETE = b"-- Dump completed"


class BackupError(RuntimeError):
    pass


def _client(program: str, url: URL, *options: str) -> dict:
    """Arguments for Popen. The password travels in the environment, not in the process list."""
    if not (path := shutil.which(program)):
        raise BackupError(f"{program} is not installed: it comes with the MySQL client")
    # Without the protocol, clients take `localhost` for the Unix socket and ignore the port.
    account = ["--protocol=TCP", f"--host={url.host}", f"--port={url.port or 3306}", f"--user={url.username}"]
    return {
        "args": [path, *account, "--default-character-set=utf8mb4", *options],
        "env": os.environ | {"MYSQL_PWD": url.password or ""},
        "stderr": subprocess.PIPE,
    }


def dump(url: URL, file: Path) -> None:
    if file.exists():
        raise BackupError(f"{file} already exists")
    options = ("--single-transaction", "--no-tablespaces", "--set-gtid-purged=OFF", "--hex-blob", url.database)
    command = _client("mysqldump", url, *options)
    handle, name = tempfile.mkstemp(dir=file.parent, prefix=f".{file.name}.")  # readable by its owner only
    partial = Path(name)
    try:
        with os.fdopen(handle, "wb") as raw, gzip.open(raw, "wb") as out:
            with subprocess.Popen(**command, stdout=subprocess.PIPE) as process:
                shutil.copyfileobj(process.stdout, out)
                error = process.stderr.read().decode(errors="replace").strip()
        if process.returncode:
            raise BackupError(f"mysqldump failed: {error}")
        partial.rename(file)
    finally:
        partial.unlink(missing_ok=True)


def _check_complete(file: Path) -> None:
    tail = b""
    try:
        with gzip.open(file) as content:
            while chunk := content.read(1 << 20):
                tail = (tail + chunk)[-200:]
    except (EOFError, gzip.BadGzipFile, zlib.error) as exc:
        raise BackupError(f"{file} is not a complete backup") from exc
    if COMPLETE not in tail:
        raise BackupError(f"{file} is not a complete backup")


def restore(url: URL, file: Path, database: str) -> dict[str, int]:
    """Returns the rows of each table restored."""
    if not re.fullmatch(r"[A-Za-z0-9_]{1,64}", database):
        raise BackupError(f"Not a valid database name: {database}")
    _check_complete(file)
    engine = create_engine(url.set(database=None), isolation_level="AUTOCOMMIT")
    tables = text("SELECT table_name FROM information_schema.tables WHERE table_schema = :d ORDER BY 1")
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql(
                f"CREATE DATABASE IF NOT EXISTS `{database}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
            )
            if connection.execute(tables, {"d": database}).first():
                raise BackupError(f"{database} is not empty; restore into a new database")
            with tempfile.TemporaryFile() as sql:
                with gzip.open(file) as content:
                    shutil.copyfileobj(content, sql)
                sql.seek(0)
                result = subprocess.run(**_client("mysql", url, database), stdin=sql)
            if result.returncode:
                raise BackupError(f"mysql failed: {result.stderr.decode(errors='replace').strip()}")
            return {
                t: connection.exec_driver_sql(f"SELECT COUNT(*) FROM `{database}`.`{t}`").scalar_one()
                for t in connection.execute(tables, {"d": database}).scalars().all()
            }
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Back up and restore the CMDB")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("dump", "restore"):
        commands.add_parser(name).add_argument("file", type=Path)
    commands.choices["restore"].add_argument("database", help="a new or empty database")
    arguments = parser.parse_args()
    try:
        url = make_url(required("MIGRATION_DATABASE_URL"))
        if arguments.command == "dump":
            dump(url, arguments.file)
            print(f"{arguments.file} written")
        else:
            for table, count in restore(url, arguments.file, arguments.database).items():
                print(f"{count:>10}  {table}")
    except DBAPIError as exc:
        sys.exit(f"MySQL: {exc.orig}")
    except (ArgumentError, BackupError, ConfigError, OSError) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
