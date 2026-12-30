# Docker Compose con Keycloak Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `docker compose up` deja un solo servidor MySQL y un Keycloak 26 ya configurado que protege la API y el servidor MCP.

**Architecture:** Keycloak guarda sus datos en otra base, `keycloak`, del mismo MySQL y con su propia cuenta. El realm `cmdb` se importa al arrancar. La API ya valida OIDC y solo cambia su configuración. El MCP gana un transporte HTTP que valida los tokens de Keycloak y audita a la persona del token; stdio sigue para quien no pueda usar HTTP.

**Tech Stack:** MySQL 8.0.40, Keycloak 26.8.4, FastMCP 4, pytest.

**Spec:** petición de Ilver del 2026-12-30: «El docker compose debe incluir servicio de base de datos único y Keycloak versión 26.x configurado para asegurar API y MCP».

## Approaches

- **MCP por HTTP con tokens (elegida):** el agente inicia sesión con OAuth y cada escritura queda a nombre de la persona.
- **MCP por stdio con un token al arrancar:** no protege nada, porque ese proceso ya tiene la contraseña de la base.
- **API y MCP dentro del compose:** no se pidió; siguen en el host con `uv`.

## Global Constraints

- Un solo servicio de base de datos en `docker-compose.yml`.
- Ninguna credencial por defecto en el repositorio.
- Los puertos se publican solo en `127.0.0.1`.
- Un token de la API no sirve en el MCP, ni al revés, salvo que lleve las dos audiencias.

## Review Focus

- Volumen de MySQL anterior a Keycloak: el script de la base debe poder repetirse a mano.
- Usuario de Keycloak sin rol: 403 en la API y `FORBIDDEN` en las tools.
- Keycloak caído: 503, no 401 ni 500, también en el MCP.
- Dos personas a la vez en el MCP: cada escritura queda a nombre de la suya.
- La cuenta de la CMDB no puede leer la base de Keycloak, ni al revés.

### Task 1: MCP por HTTP

**Files:** Create `app/mcp_http.py`; Modify `app/mcp_server.py`; Test `tests/integration/test_mcp_http.py`

**Interfaces:** Produces `app.mcp_http:app` (ASGI). Variables `MCP_AUDIENCE` y `MCP_PUBLIC_URL`.

- [x] Pruebas: sin token 401 con metadatos; token de la API 401; rol lector no escribe; escritura auditada con el sujeto del token; dos sujetos a la vez; emisor caído 503
- [x] Verlas fallar, implementar, verlas pasar

### Task 2: Compose, realm y `.env`

**Files:** Create `deploy/mysql/10-keycloak.sh`, `deploy/keycloak/cmdb-realm.json`, `scripts/login.py`; Modify `docker-compose.yml`, `scripts/dev_env.py`; Move `scripts/dev_idp.py` a `tests/idp.py`; Test `tests/e2e/test_keycloak.py`

- [x] Pruebas contra Keycloak real: cada rol en la API; el flujo OAuth del agente en el MCP; `login` por dispositivo; aislamiento de las dos bases
- [x] Verlas fallar, implementar, verlas pasar
- [x] Job `compose` en la CI

### Task 3: Documentación

- [x] `README.md`, `docs/seguridad.md`, `docs/mcp.md`, `AGENTS.md`, C4
