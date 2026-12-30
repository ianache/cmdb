# Usar el servidor MCP desde Claude Code y Codex

El servidor `app/mcp_server.py` funciona por **stdio**: el agente lo arranca como un proceso local. No hace falta levantar la API REST.

## 1. Preparar el entorno

Necesitas [uv](https://docs.astral.sh/uv/) y Docker. Desde la raíz del repositorio:

```bash
python3 scripts/dev_env.py                 # crea .env con contraseñas aleatorias
set -a; . ./.env; set +a
docker compose up -d --wait                # MySQL 8.0
uv sync                                    # instala dependencias antes de que lo arranque el agente
uv run alembic upgrade head                # crea o actualiza el esquema (ver database.md)
uv run python -m app.db.grants cmdb_app    # limita la cuenta de la aplicación
docker exec -i -e MYSQL_PWD="$MYSQL_ROOT_PASSWORD" cmdb-mysql8 mysql -uroot --default-character-set=utf8mb4 cmdb_traceability < db/seed/V2__seed_catalogs_and_examples.sql
```

En los ejemplos, sustituye `/ruta/a/cmdb` por la ruta absoluta del repositorio. `--env-file` toma de `.env` la conexión y la identidad, así que ninguna contraseña queda en la configuración del agente.

### Identidad

El servidor no arranca sin identidad. Todo lo que escribe queda auditado con ella:

| Variable | Valor |
|---|---|
| `MCP_ACTOR` | Nombre de quien responde por el agente. Se guarda como `mcp:<nombre>`. |
| `MCP_ROLES` | Uno o varios roles separados por comas: `cmdb-reader` (solo consulta), `cmdb-editor`, `cmdb-admin`. |

`dev_env.py` pone tu usuario del sistema y `cmdb-editor`. Usa `cmdb-reader` si el agente solo debe consultar.

## 2. Claude Code

```bash
claude mcp add --scope user --transport stdio cmdb -- \
  uv run --directory /ruta/a/cmdb --env-file /ruta/a/cmdb/.env python -m app.mcp_server
```

`--scope user` lo deja disponible en todos tus proyectos. Sin esa opción queda solo en el proyecto actual.

Para compartirlo con quien clone el repositorio, crea `.mcp.json` en la raíz (Claude Code pide aprobarlo la primera vez):

```json
{
  "mcpServers": {
    "cmdb": {
      "command": "uv",
      "args": ["run", "--directory", "${CLAUDE_PROJECT_DIR:-.}", "--env-file", ".env", "python", "-m", "app.mcp_server"]
    }
  }
}
```

Comprueba con `claude mcp list` (debe decir `Connected`; si dice que la carpeta no es de confianza, abre antes `claude` en ella) o con `/mcp` dentro de Claude Code.

Las tools aparecen como `mcp__cmdb__<tool>`. Para permitir la consulta de impacto sin confirmación, añade `mcp__cmdb__tool_analyze_change_impact` a `permissions.allow` en tu configuración; deja que las de escritura sigan pidiendo confirmación.

## 3. Codex

```bash
codex mcp add cmdb -- \
  uv run --directory /ruta/a/cmdb --env-file /ruta/a/cmdb/.env python -m app.mcp_server
```

O edita `~/.codex/config.toml` (o `.codex/config.toml` en un proyecto de confianza):

```toml
[mcp_servers.cmdb]
command = "uv"
args = ["run", "--directory", "/ruta/a/cmdb", "--env-file", "/ruta/a/cmdb/.env", "python", "-m", "app.mcp_server"]
startup_timeout_sec = 60            # el primer arranque de uv puede superar los 10 s por defecto
default_tools_approval_mode = "prompt"

[mcp_servers.cmdb.tools.tool_analyze_change_impact]
approval_mode = "approve"           # solo lectura
```

Comprueba con `codex mcp list` o con `/mcp` dentro de Codex.

## 4. Herramientas

Las seis usan las mismas reglas que la API REST. Los errores de dominio llegan como `CODIGO: mensaje` (por ejemplo `DOMAIN_TEMPORAL_OVERLAP: ...`). Las de escritura aceptan además `reason` (hasta 500 caracteres), que queda en la auditoría.

| Tool | Qué hace | Argumentos |
|---|---|---|
| `tool_analyze_change_impact` | CIs, funcionalidades, historias, criterios y casos de prueba afectados por un CI. Solo lectura. | `ci_id`; opcionales `as_of` (ISO 8601) y `max_depth` (0 a 20; 5) |
| `tool_create_rel_atomic` | Crea una relación entre dos CIs. | `payload`: `guid` (UUID nuevo), `rel_type_id`, `from_date`, `thru_date` opcional, `roles` (dos, `role_slot` 1 y 2, cada uno con `rel_role_type_id` y `ci_id`); `idempotency_key` (8 a 128 caracteres) |
| `tool_supersede_rel` | Cierra una relación abierta y crea su sucesora. | `rel_guid`, `payload`: `effective_date`, `new_guid`, `new_roles`; `idempotency_key` (8 a 128 caracteres) |
| `tool_link_functionality_edge` | Añade una subfuncionalidad. Rechaza ciclos. | `parent_id`, `child_id` |
| `tool_create_user_story` | Crea una historia con sus criterios. | `payload`: `external_key`, `title`, `functionality_id`; opcionales `epic_id`, `acceptance_criteria` |
| `tool_register_test_case` | Registra un caso de prueba. | `payload`: `code`, `title`, `functionality_id`; opcionales `ac_ids`, `steps_ref` |

### Datos de ejemplo

La semilla del paso 1 crea el ejemplo *Portal Web / Microservice Kilometraje*. En una base recién creada quedan así: CI 1 (portal) y CI 2 (microservicio), relación de composición entre ambos, tipo de relación 2 (`HIERARCHY`) con tipos de rol 3 y 4, y la funcionalidad 1.

Peticiones de ejemplo para el agente:

- «Analiza el impacto de cambiar el CI 2.»
- «Crea una relación de tipo 2 desde hoy: el CI 1 en el slot 1 con rol 3 y el CI 2 en el slot 2 con rol 4.»
- «Registra el caso de prueba TC-KM-01, "Cálculo de kilometraje", en la funcionalidad 1.»

## 5. Limitaciones actuales

- **No hay tools de consulta de catálogos:** el agente no puede buscar CIs ni tipos; dale los identificadores o consúltalos por REST.
- **La identidad se declara, no se demuestra:** quien configura el servidor ya tiene la contraseña de la base de datos y elige el nombre. La auditoría distingue estas escrituras por su canal, `MCP`. Entrega esa contraseña solo a quien responda por ellas.

## Problemas frecuentes

| Síntoma | Causa probable |
|---|---|
| El servidor no conecta | Ruta incorrecta en `--directory`, o `uv` no está en el `PATH` del agente. Prueba el mismo comando en una terminal: debe quedarse esperando. |
| `Can't connect to MySQL server` | El contenedor no está arriba: `docker compose up -d --wait`. |
| `MCP_ACTOR is not set` o `MCP_ROLES is not set` | Falta la identidad: revisa `.env` y la ruta de `--env-file`. |
| `FORBIDDEN` | El rol de `MCP_ROLES` no permite esa tool. |
| `DOMAIN_NOT_FOUND` | Algún identificador no existe. |
