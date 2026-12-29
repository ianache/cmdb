# github.com/ianache/cmdb — Configuration Management & Trazabilidad

Servicio backend en **FastAPI**, **FastMCP** y **MySQL 8.0** que materializa el modelo conceptual canónico de Configuration Management (CMDB tipada por roles, vigencia temporal con `guid`, DAG reutilizable de funcionalidades y trazabilidad ágil/QA).

## Arranque local (MySQL 8.0 + FastAPI)

```bash
docker compose up -d --wait
uv sync
uv run alembic upgrade head    # crea o actualiza el esquema; ver docs/database.md
mysql -h 127.0.0.1 -uroot -proot_dev_password --default-character-set=utf8mb4 cmdb_traceability < db/seed/V2__seed_catalogs_and_examples.sql
uv sync
export DATABASE_URL="mysql+pymysql://cmdb_app:cmdb_app_password@127.0.0.1:3306/cmdb_traceability"
uv run uvicorn app.main:app --reload --port 8000
```

## API (`/api/v1`)

| Área | Endpoints |
|---|---|
| Catálogos y CIs | `POST/GET /ci-types`, `POST /cis`, `GET/PATCH /cis/{id}`, `POST/GET /rel-types` |
| Relaciones | `POST/GET /rels`, `POST /rels/{guid}/close`, `POST /rels/{guid}/supersede` |
| Funcionalidades | `POST /functionalities`, `POST /functionalities/{id}/edges`, `GET /functionalities/{id}/ancestors`, `/descendants`, `/test-cases` |
| Trazabilidad | `POST/GET /epics`, `POST /user-stories`, `GET /user-stories/{id}`, `POST /user-stories/{id}/acs`, `POST /test-cases` |
| Impacto | `GET /impact/cis/{id}?as_of=&max_depth=` |

El contrato completo está en `/docs` con la API en marcha. `POST /rels` y `supersede` exigen `Idempotency-Key`; en el resto de escrituras es opcional. Las fechas sin zona horaria se toman como UTC. Cada respuesta lleva `X-Request-ID` y cada llamada deja un log JSON.

La vigencia es inclusiva al consultar: en el instante exacto de un reemplazo aparecen la relación anterior y la nueva.

La API **no tiene autenticación**: no la expongas.

El esquema está versionado con Alembic: ver [docs/database.md](docs/database.md).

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
