# Usar el servidor MCP desde Claude Code y Codex

Hay dos formas de conectarlo:

| | HTTP (recomendada) | stdio |
|---|---|---|
| Quién actúa | La persona que inicia sesión en Keycloak, con sus roles | La identidad escrita en `.env` |
| Qué necesita el agente | La dirección del servidor | El repositorio y la contraseña de la base de datos |
| Quién lo arranca | Tú, con `uvicorn` | El agente, como proceso local |

## 1. Preparar el entorno

Sigue el [arranque local del README](../README.md#arranque-local-mysql-80-keycloak-26-y-fastapi) hasta la carga de datos de ejemplo. No hace falta levantar la API REST.

## 2. HTTP con Keycloak

Arranca el servidor en una terminal con las variables de `.env` cargadas:

```bash
uv run uvicorn app.mcp_http:app --port 8001
```

**Claude Code**

```bash
claude mcp add --scope user --transport http --client-id cmdb-agent --callback-port 8765 cmdb http://127.0.0.1:8001/mcp
claude mcp login cmdb
```

El puerto 8765 está registrado en Keycloak; no lo cambies. `claude mcp list` debe decir `Connected`.

**Codex**

```bash
codex mcp add cmdb --url http://127.0.0.1:8001/mcp --oauth-client-id cmdb-agent
codex mcp login cmdb
```

En ambos se abre el navegador para entrar en Keycloak, por ejemplo como `dev-editor` con la contraseña `CMDB_DEV_PASSWORD` de `.env`. Todo lo que escriba el agente queda auditado a nombre de esa persona, con el canal `MCP`.

**Otros clientes.** El servidor publica sus metadatos OAuth, así que sirve cualquiera que acepte un identificador de cliente ya registrado (`cmdb-agent`). Su dirección de retorno debe ser `http://127.0.0.1:<puerto>/callback`. Si el cliente solo admite un token fijo, usa el de `scripts/login.py`, que dura una hora.

## 3. stdio, sin Keycloak

En los ejemplos, sustituye `/ruta/a/cmdb` por la ruta absoluta del repositorio. `--env-file` toma de `.env` la conexión y la identidad, así que ninguna contraseña queda en la configuración del agente.

```bash
claude mcp add --scope user --transport stdio cmdb -- \
  uv run --directory /ruta/a/cmdb --env-file /ruta/a/cmdb/.env python -m app.mcp_server

codex mcp add cmdb -- \
  uv run --directory /ruta/a/cmdb --env-file /ruta/a/cmdb/.env python -m app.mcp_server
```

En Codex, añade `startup_timeout_sec = 60` a `[mcp_servers.cmdb]` en `~/.codex/config.toml`: el primer arranque de `uv` puede superar los 10 s por defecto.

El servidor no arranca sin identidad:

| Variable | Valor |
|---|---|
| `MCP_ACTOR` | Nombre de quien responde por el agente. Se guarda como `mcp:<nombre>` |
| `MCP_ROLES` | Uno o varios roles separados por comas: `cmdb-reader` (solo consulta), `cmdb-editor`, `cmdb-admin` |

`dev_env.py` pone tu usuario del sistema y `cmdb-editor`. Esta identidad se declara, no se demuestra: quien configura el servidor ya tiene la contraseña de la base de datos. Entrégala solo a quien responda por esas escrituras.

### Permisos en el agente

Para consultar sin confirmación, permite solo las dos tools de lectura y deja que las de escritura sigan preguntando:

- **Claude Code:** añade `mcp__cmdb__tool_analyze_change_impact` y `mcp__cmdb__tool_search_cis` a `permissions.allow`.
- **Codex:** pon `default_tools_approval_mode = "prompt"` en `[mcp_servers.cmdb]` y `approval_mode = "approve"` en `[mcp_servers.cmdb.tools.tool_analyze_change_impact]` y `[mcp_servers.cmdb.tools.tool_search_cis]`.

## 4. Herramientas

Todas usan las mismas reglas que la API REST. Los errores de dominio llegan como `CODIGO: mensaje` (por ejemplo `DOMAIN_TEMPORAL_OVERLAP: ...`). Las de escritura aceptan además `reason` (hasta 500 caracteres), que queda en la auditoría, y `change_ref` y `emergency`, que algunos CIs exigen ([cambio-y-verificacion.md](cambio-y-verificacion.md#referencia-de-cambio)).

| Tool | Qué hace | Argumentos |
|---|---|---|
| `tool_search_cis` | Busca CIs y devuelve sus identificadores. Solo lectura. | `filters` opcional: los de [inventario.md](inventario.md#búsqueda) |
| `tool_analyze_change_impact` | CIs, servicios con sus ofertas, funcionalidades, historias, criterios y casos de prueba afectados por un CI. Solo lectura. | `ci_id`; opcionales `as_of` (ISO 8601) y `max_depth` (0 a 20; 5) |
| `tool_list_discrepancies` | Diferencias entre la CMDB y una fuente o una verificación. Solo lectura. | `filters` opcional: `open` (por defecto, solo las abiertas), `ci_id`, `source` |
| `tool_compare_baseline` | Altas, bajas y cambios desde una línea base. Solo lectura. | `baseline_id`; `against` opcional, otra línea base |
| `tool_list_agreements` | Contratos con proveedores. Solo lectura. | `filters` opcional: `status`, `supplier_id`, `ci_id`, `expires_within_days` |
| `tool_list_findings` | Hallazgos de herramientas externas, como vulnerabilidades. Solo lectura. | `filters` opcional: `open` (por defecto, solo los abiertos), `ci_id`, `party_id`, `responsible_role`, `severity`, `source` |
| `tool_get_indicators` | Completitud, exactitud y vigencia de la información. Solo lectura. | `group_by` opcional: `ci_type` u `owner` |
| `tool_create_rel_atomic` | Crea una relación entre dos CIs. | `payload`: `guid` (UUID nuevo), `rel_type_id`, `from_date`, `thru_date` opcional, `roles` (dos, `role_slot` 1 y 2, cada uno con `rel_role_type_id` y `ci_id`); `idempotency_key` (8 a 128 caracteres) |
| `tool_supersede_rel` | Cierra una relación abierta y crea su sucesora. | `rel_guid`, `payload`: `effective_date`, `new_guid`, `new_roles`; `idempotency_key` (8 a 128 caracteres) |
| `tool_link_functionality_edge` | Añade una subfuncionalidad. Rechaza ciclos. | `parent_id`, `child_id` |
| `tool_create_user_story` | Crea una historia con sus criterios. | `payload`: `external_key`, `title`, `functionality_id`; opcionales `epic_id`, `acceptance_criteria` |
| `tool_register_test_case` | Registra un caso de prueba. | `payload`: `code`, `title`, `functionality_id`; opcionales `ac_ids`, `steps_ref` |

### Datos de ejemplo

La semilla del arranque local crea el ejemplo *Portal Web / Microservice Kilometraje*. En una base recién creada quedan así: CI 1 (portal) y CI 2 (microservicio), relación de composición entre ambos, tipo de relación 6 (`HIERARCHY`) con tipos de rol 11 y 12, la funcionalidad 1 y el servicio *Movilidad* (CI 3), que se apoya en el portal.

Peticiones de ejemplo para el agente:

- «¿Qué CIs activos no tienen criticidad?»
- «Analiza el impacto de cambiar el CI 2.»
- «¿Qué contratos vencen en los próximos 60 días?»
- «¿Qué CIs tratan datos por encima de su clasificación?»
- «¿Qué servicios se ven afectados si cambia el CI 2, y por qué ruta?»
- «Crea una relación de tipo 6 desde hoy: el CI 1 en el slot 1 con rol 11 y el CI 2 en el slot 2 con rol 12.»
- «Registra el caso de prueba TC-KM-01, "Cálculo de kilometraje", en la funcionalidad 1.»

## 5. Limitaciones actuales

- **No hay tools de consulta de tipos de relación ni de funcionalidades:** dale al agente esos identificadores o consúltalos por REST. Los CIs sí puede buscarlos.

## Problemas frecuentes

| Síntoma | Causa probable |
|---|---|
| El servidor stdio no conecta | Ruta incorrecta en `--directory`, o `uv` no está en el `PATH` del agente. Prueba el mismo comando en una terminal: debe quedarse esperando. |
| `Can't connect to MySQL server` | El contenedor no está arriba: `docker compose up -d --wait`. |
| `Needs authentication` en Claude Code | Falta iniciar sesión: `claude mcp login cmdb`. |
| Keycloak responde `Invalid parameter: redirect_uri` | El cliente usa otra dirección de retorno: en Claude Code, revisa `--callback-port 8765`. |
| `503 AUTH_UNAVAILABLE` | Keycloak no responde: `docker compose up -d --wait`. |
| `MCP_ACTOR is not set` o `MCP_ROLES is not set` | Falta la identidad: revisa `.env` y la ruta de `--env-file`. |
| `FORBIDDEN` | El rol de la persona, o el de `MCP_ROLES`, no permite esa tool. |
| `DOMAIN_NOT_FOUND` | Algún identificador no existe. |
