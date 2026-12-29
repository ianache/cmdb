# Usar el servidor MCP desde Claude Code y Codex

El servidor `app/mcp_server.py` funciona por **stdio**: el agente lo arranca como un proceso local. No hace falta levantar la API REST.

## 1. Preparar el entorno

Necesitas [uv](https://docs.astral.sh/uv/) y Docker. Desde la raíz del repositorio:

```bash
docker compose up -d --wait   # MySQL 8.0 con el esquema aplicado
docker exec -i cmdb-mysql8 mysql --default-character-set=utf8mb4 -uroot -proot_dev_password cmdb_traceability < db/seed/V2__seed_catalogs_and_examples.sql
uv sync                       # instala dependencias antes de que lo arranque el agente
```

En los ejemplos, sustituye `/ruta/a/cmdb` por la ruta absoluta del repositorio. La contraseña es la de desarrollo de `docker-compose.yml`: no la uses fuera de tu equipo.

## 2. Claude Code

```bash
claude mcp add --scope user \
  --env DATABASE_URL=mysql+pymysql://cmdb_app:cmdb_app_password@127.0.0.1:3306/cmdb_traceability \
  --transport stdio cmdb -- uv run --directory /ruta/a/cmdb python -m app.mcp_server
```

`--scope user` lo deja disponible en todos tus proyectos. Sin esa opción queda solo en el proyecto actual.

Para compartirlo con quien clone el repositorio, crea `.mcp.json` en la raíz (Claude Code pide aprobarlo la primera vez):

```json
{
  "mcpServers": {
    "cmdb": {
      "command": "uv",
      "args": ["run", "--directory", "${CLAUDE_PROJECT_DIR:-.}", "python", "-m", "app.mcp_server"],
      "env": {
        "DATABASE_URL": "${DATABASE_URL:-mysql+pymysql://cmdb_app:cmdb_app_password@127.0.0.1:3306/cmdb_traceability}"
      }
    }
  }
}
```

Comprueba con `claude mcp list` (debe decir `Connected`; si dice que la carpeta no es de confianza, abre antes `claude` en ella) o con `/mcp` dentro de Claude Code.

Las tools aparecen como `mcp__cmdb__<tool>`. Para permitir la consulta de impacto sin confirmación, añade `mcp__cmdb__tool_analyze_change_impact` a `permissions.allow` en tu configuración; deja que las de escritura sigan pidiendo confirmación.

## 3. Codex

```bash
codex mcp add cmdb \
  --env DATABASE_URL=mysql+pymysql://cmdb_app:cmdb_app_password@127.0.0.1:3306/cmdb_traceability \
  -- uv run --directory /ruta/a/cmdb python -m app.mcp_server
```

O edita `~/.codex/config.toml` (o `.codex/config.toml` en un proyecto de confianza):

```toml
[mcp_servers.cmdb]
command = "uv"
args = ["run", "--directory", "/ruta/a/cmdb", "python", "-m", "app.mcp_server"]
startup_timeout_sec = 60            # el primer arranque de uv puede superar los 10 s por defecto
default_tools_approval_mode = "prompt"

[mcp_servers.cmdb.env]
DATABASE_URL = "mysql+pymysql://cmdb_app:cmdb_app_password@127.0.0.1:3306/cmdb_traceability"

[mcp_servers.cmdb.tools.tool_analyze_change_impact]
approval_mode = "approve"           # solo lectura
```

Comprueba con `codex mcp list` o con `/mcp` dentro de Codex.

## 4. Herramientas

| Tool | Qué hace | Argumentos |
|---|---|---|
| `tool_analyze_change_impact` | Funcionalidades afectadas por un CI, con conteo de historias, criterios y casos de prueba. Solo lectura. | `ci_id`; opcionales `as_of` (ISO 8601) y `max_depth` (5) |
| `tool_create_rel_atomic` | Crea una relación entre dos CIs. | `payload`: `guid` (UUID nuevo), `rel_type_id`, `from_date`, `thru_date` opcional, `roles` (dos, `role_slot` 1 y 2, cada uno con `rel_role_type_id` y `ci_id`) |
| `tool_register_test_case` | Registra un caso de prueba. | `payload`: `code`, `title`, `functionality_id`; opcionales `ac_ids`, `steps_ref` |

### Datos de ejemplo

La semilla trae tipos de CI y de relación, pero ningún CI. Para probar las tools, carga estos datos una vez:

```bash
docker exec -i cmdb-mysql8 mysql --default-character-set=utf8mb4 -uroot -proot_dev_password cmdb_traceability <<'SQL'
INSERT INTO ci (ci_type_id, external_key, name) VALUES
 ((SELECT id FROM ci_type WHERE code='WEB_PORTAL'), 'portal-clientes', 'Portal de clientes'),
 ((SELECT id FROM ci_type WHERE code='MICROSERVICE'), 'svc-pagos', 'Servicio de pagos');
INSERT INTO rel_role_type (rel_type_id, allowed_ci_type_id, role_slot, name, description)
 SELECT r.id, t.id, 1, 'whole', 'Todo' FROM rel_type r, ci_type t WHERE r.code='COMPOSITION' AND t.code='WEB_PORTAL';
INSERT INTO rel_role_type (rel_type_id, allowed_ci_type_id, role_slot, name, description)
 SELECT r.id, t.id, 2, 'part', 'Parte' FROM rel_type r, ci_type t WHERE r.code='COMPOSITION' AND t.code='MICROSERVICE';
INSERT INTO functionality (code, name, anchor_ci_id)
 SELECT 'F-PAGOS', 'Pagar en línea', id FROM ci WHERE external_key='portal-clientes';
SQL
```

En una base recién creada, los identificadores quedan así: CIs 1 (portal) y 2 (servicio), tipo de relación 1 (`COMPOSITION`), tipos de rol 1 y 2, funcionalidad 1.

Peticiones de ejemplo para el agente:

- «Analiza el impacto de cambiar el CI 1.»
- «Crea una relación de tipo 1 desde hoy: el CI 1 en el slot 1 con rol 1 y el CI 2 en el slot 2 con rol 2.»
- «Registra el caso de prueba TC-PAGOS-01, "Pago aprobado", en la funcionalidad 1.»

## 5. Limitaciones actuales

- **No hay tools de consulta de catálogos:** el agente no puede buscar CIs ni tipos; dale los identificadores.
- **Sin autenticación:** quien use el servidor escribe directamente en la base de datos. No lo apuntes a datos reales.
- **Sin idempotencia:** repetir `tool_create_rel_atomic` con otro `guid` crea otra relación, y tampoco se rechazan vigencias solapadas.
- **Errores sin código de dominio:** los fallos llegan como texto y pueden incluir la sentencia SQL.
- **Faltan tools del PRD:** `tool_supersede_rel`, `tool_link_functionality_edge` y `tool_create_user_story`.

## Problemas frecuentes

| Síntoma | Causa probable |
|---|---|
| El servidor no conecta | Ruta incorrecta en `--directory`, o `uv` no está en el `PATH` del agente. Prueba el mismo comando en una terminal: debe quedarse esperando. |
| `Can't connect to MySQL server` | El contenedor no está arriba: `docker compose up -d --wait`. |
| `foreign key constraint fails` | Algún identificador no existe. |
