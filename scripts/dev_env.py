"""Writes a .env for local development, with random passwords: `python3 scripts/dev_env.py`."""
import getpass
import os
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def content() -> str:
    root, app, keycloak, admin, users = (secrets.token_hex(16) for _ in range(5))
    server = "127.0.0.1:3306/cmdb_traceability"
    actor = re.sub(r"[^A-Za-z0-9_.-]", "-", getpass.getuser())
    return f"""\
MYSQL_ROOT_PASSWORD={root}
MYSQL_PASSWORD={app}
# The application: reads, writes and only adds to the audit trail.
DATABASE_URL=mysql+pymysql://cmdb_app:{app}@{server}
# Migrations, grants and backups only.
MIGRATION_DATABASE_URL=mysql+pymysql://root:{root}@{server}
# Keycloak: its database account, its console (user admin) and the users dev-reader, dev-editor,
# dev-admin and dev-auditor. It reads the last two only when it creates its database.
KEYCLOAK_DB_PASSWORD={keycloak}
KEYCLOAK_ADMIN_PASSWORD={admin}
CMDB_DEV_PASSWORD={users}
OIDC_ISSUER=http://localhost:8080/realms/cmdb
OIDC_AUDIENCE=cmdb-api
OIDC_ROLES_CLAIM=realm_access.roles
MCP_AUDIENCE=cmdb-mcp
MCP_PUBLIC_URL=http://127.0.0.1:8001
# Only for the MCP server over stdio.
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
