# github.com/ianache/cmdb — Configuration Management & Trazabilidad

Servicio backend en **FastAPI**, **FastMCP** y **MySQL 8.0** que materializa el modelo conceptual canónico de Configuration Management (CMDB tipada por roles, vigencia temporal con `guid`, DAG reutilizable de funcionalidades y trazabilidad ágil/QA).

## Arranque local (MySQL 8.0, Keycloak 26 y FastAPI)

```bash
python3 scripts/dev_env.py                 # crea .env con contraseñas aleatorias
set -a; . ./.env; set +a                   # en cada terminal
docker compose up -d --wait                # un MySQL para todo y Keycloak ya configurado; la primera vez tarda cerca de un minuto
uv sync
uv run alembic upgrade head                # crea o actualiza el esquema; ver docs/database.md
uv run python -m app.db.grants cmdb_app    # limita la cuenta de la aplicación; repetir tras cada migración
docker exec -i -e MYSQL_PWD="$MYSQL_ROOT_PASSWORD" cmdb-mysql8 mysql -uroot --default-character-set=utf8mb4 cmdb_traceability < db/seed/V2__seed_catalogs_and_examples.sql
uv run uvicorn app.main:app --reload --port 8000   # API
uv run uvicorn app.mcp_http:app --port 8001        # servidor MCP, en otra terminal
```

Para llamar a la API, obtén un token. El comando muestra una dirección: ábrela y entra como `dev-reader`, `dev-editor`, `dev-admin` o `dev-auditor`, con la contraseña `CMDB_DEV_PASSWORD` de `.env`.

```bash
export CMDB_TOKEN=$(uv run python -m scripts.login)      # dura una hora
curl -H "Authorization: Bearer $CMDB_TOKEN" http://127.0.0.1:8000/api/v1/ci-types
```

La consola de Keycloak está en <http://localhost:8080/admin> (usuario `admin`, contraseña `KEYCLOAK_ADMIN_PASSWORD`).

Si ya tenías una instalación sin Keycloak, sigue [estos pasos](docs/seguridad.md#añadir-keycloak-a-una-instalación-anterior).

## Acceso y auditoría

Todas las llamadas exigen un token OIDC y un rol, y cada escritura deja un evento de auditoría. La configuración, los roles y las copias de seguridad están en [docs/seguridad.md](docs/seguridad.md).

## API (`/api/v1`)

| Área | Endpoints |
|---|---|
| Catálogos | `POST/GET /ci-types`, `POST/GET /rel-types`, `PATCH /rel-types/{id}`, `POST/GET /parties`, `PATCH /parties/{id}` |
| CIs | `POST/GET /cis`, `GET/PATCH /cis/{id}`, `GET /cis/{id}/history`, `GET/POST /cis/{id}/responsibles`, `POST /cis/{id}/responsibles/{role}/close` |
| Servicios | `GET /service-catalog`, `POST/GET /offerings`, `PATCH /offerings/{id}` |
| Relaciones | `POST/GET /rels`, `POST /rels/{guid}/close`, `POST /rels/{guid}/supersede` |
| Funcionalidades | `POST /functionalities`, `PATCH /functionalities/{id}`, `POST /functionalities/{id}/edges`, `POST /functionalities/{id}/edges/{child_id}/close`, `GET /functionalities/{id}/ancestors`, `/descendants`, `/test-cases` |
| Trazabilidad | `POST/GET /epics`, `POST /user-stories`, `GET /user-stories/{id}`, `POST /user-stories/{id}/acs`, `POST /test-cases` |
| Impacto | `GET /impact/cis/{id}?as_of=&max_depth=` |
| Cambios | `GET/PATCH /change-policy`, `GET /emergency-changes`, `POST /emergency-changes/{id}/regularize` |
| Fuentes y cargas | `POST/GET /sources`, `PATCH /sources/{code}`, `POST /sources/{code}/loads`, `GET /cis/{id}/sources` |
| Verificación | `GET/PATCH /verification-policy`, `POST/GET /cis/{id}/verifications`, `GET /discrepancies`, `POST /discrepancies/{id}/resolve` |
| Líneas base | `POST/GET /baselines`, `GET /baselines/{id}`, `GET /baselines/{id}/comparison?against=` |
| Contratos | `POST/GET /agreements`, `GET/PATCH /agreements/{id}`, `POST /agreements/{id}/cis`, `POST /agreements/{id}/cis/{ci_id}/close` |
| Riesgo y calidad | `GET /cis/{id}/information`, `POST /sources/{code}/findings`, `GET /findings`, `GET /indicators?group_by=` |
| Auditoría | `GET /audit-events?object_type=&object_id=&actor=&change_ref=&from=&to=&cursor=&limit=` |

El contrato completo está en `/docs` con la API en marcha. `POST /rels` y `supersede` exigen `Idempotency-Key`; en el resto de escrituras es opcional. La cabecera opcional `X-Change-Reason` guarda el motivo de una escritura. Las fechas sin zona horaria se toman como UTC. Cada respuesta lleva `X-Request-ID` y cada llamada deja un log JSON.

Las reglas de los CIs (atributos, responsables, etapas, búsqueda e historial) están en [docs/inventario.md](docs/inventario.md); los servicios, sus ofertas y el impacto, en [docs/servicios.md](docs/servicios.md); la referencia de cambio, las cargas, la verificación y las líneas base, en [docs/cambio-y-verificacion.md](docs/cambio-y-verificacion.md); los contratos, los activos de información, las vulnerabilidades y los indicadores, en [docs/riesgo-y-calidad.md](docs/riesgo-y-calidad.md).

La vigencia de las relaciones es inclusiva al consultar: en el instante exacto de un reemplazo aparecen la relación anterior y la nueva.

El esquema está versionado con Alembic: ver [docs/database.md](docs/database.md).

## Agentes (MCP)

Para usar las tools desde Claude Code o Codex, sigue la [guía del servidor MCP](docs/mcp.md).

## Pruebas

```bash
uv run pytest tests/unit          # sin base de datos
uv run pytest tests/integration   # requiere la base de datos del arranque local
uv run pytest tests/e2e           # requiere también Keycloak y los puertos 8000 y 8001 libres
```

El workflow `ci` ejecuta las tres en cada push y en cada pull request.

## Alcance

- [Análisis de brechas](docs/alcance/analisis-brechas.md) frente a ITIL 4, CSDM, ISO 20000 e ISO 27001.
- [Alcance de los MVP](docs/alcance/alcance-mvp.md). Los cinco están implementados.

## Diagramas C4

El modelo está en [`docs/c4/workspace.dsl`](docs/c4/workspace.dsl) (Structurizr DSL). Al cambiarlo, el workflow `c4` regenera los SVG y los guarda en la misma rama. Para generarlos en local: `scripts/render-c4.sh` (requiere Docker).

![Contexto](docs/c4/1-contexto.svg)
![Contenedores](docs/c4/2-contenedores.svg)

Componentes: [API REST](docs/c4/3-componentes-api.svg) · [Servidor MCP](docs/c4/3-componentes-mcp.svg)
