# github.com/ianache/cmdb — Configuration Management & Trazabilidad

Servicio backend en **FastAPI**, **FastMCP** y **MySQL 8.0** que materializa el modelo conceptual canónico de Configuration Management (CMDB tipada por roles, vigencia temporal con `guid`, DAG reutilizable de funcionalidades y trazabilidad ágil/QA).

## Arranque local (MySQL 8.0 + FastAPI)

```bash
docker compose up -d --wait   # el primer arranque aplica db/migrations automáticamente
mysql -h 127.0.0.1 -uroot -proot_dev_password cmdb_traceability < db/seed/V2__seed_catalogs_and_examples.sql
uv sync
export DATABASE_URL="mysql+pymysql://cmdb_app:cmdb_app_password@127.0.0.1:3306/cmdb_traceability"
uv run uvicorn app.main:app --reload --port 8000
```

## Agentes (MCP)

Para usar las tools desde Claude Code o Codex, sigue la [guía del servidor MCP](docs/mcp.md).

## Pruebas

```bash
uv run pytest tests/unit          # sin base de datos
uv run pytest tests/integration   # requiere MySQL (docker compose up -d --wait)
```

El workflow `ci` ejecuta ambas en cada push y en cada pull request.

## Diagramas C4

El modelo está en [`docs/c4/workspace.dsl`](docs/c4/workspace.dsl) (Structurizr DSL). Al cambiarlo, el workflow `c4` regenera los SVG y los guarda en la misma rama. Para generarlos en local: `scripts/render-c4.sh` (requiere Docker).

![Contexto](docs/c4/1-contexto.svg)
![Contenedores](docs/c4/2-contenedores.svg)

Componentes: [API REST](docs/c4/3-componentes-api.svg) · [Servidor MCP](docs/c4/3-componentes-mcp.svg)
