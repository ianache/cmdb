"""Writes a .env for local development, with random passwords: `python3 scripts/dev_env.py`."""
import getpass
import os
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def content() -> str:
    root, app = secrets.token_hex(16), secrets.token_hex(16)
    server = "127.0.0.1:3306/cmdb_traceability"
    actor = re.sub(r"[^A-Za-z0-9_.-]", "-", getpass.getuser())
    return f"""\
MYSQL_ROOT_PASSWORD={root}
MYSQL_PASSWORD={app}
# The application: reads, writes and only adds to the audit trail.
DATABASE_URL=mysql+pymysql://cmdb_app:{app}@{server}
# Migrations, grants and backups only.
MIGRATION_DATABASE_URL=mysql+pymysql://root:{root}@{server}
# scripts/dev_idp.py
OIDC_ISSUER=http://127.0.0.1:9000
OIDC_AUDIENCE=cmdb-api
MCP_ACTOR={actor}
MCP_ROLES=cmdb-editor
"""


def main() -> None:
    path = ROOT / ".env"
    try:
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        sys.exit(f"{path} already exists; its passwords belong to your database, so it is left alone.")
    with os.fdopen(handle, "w", encoding="utf-8") as file:
        file.write(content())
    print(f"{path} written")


if __name__ == "__main__":
    main()
