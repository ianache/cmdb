# github.com/ianache/cmdb — Configuration Management & Trazabilidad

Servicio backend en **FastAPI**, **FastMCP** y **MySQL 8.0** que materializa el modelo conceptual canónico de Configuration Management (CMDB tipada por roles, vigencia temporal con `guid`, DAG reutilizable de funcionalidades y trazabilidad ágil/QA).

## Arranque local (MySQL 8.0 + FastAPI)

```bash
docker compose up -d
mysql -h 127.0.0.1 -uroot -proot_dev_password cmdb_traceability < db/migrations/V1__init_cmdb_traceability.sql
mysql -h 127.0.0.1 -uroot -proot_dev_password cmdb_traceability < db/seed/V2__seed_catalogs_and_examples.sql
uv sync
export DATABASE_URL="mysql+pymysql://cmdb_app:cmdb_app_password@127.0.0.1:3306/cmdb_traceability"
uv run uvicorn app.main:app --reload --port 8000
```

## Pruebas

```bash
uv run pytest -v
```
