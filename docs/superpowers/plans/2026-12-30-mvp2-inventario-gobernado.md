# MVP 2: inventario gobernado Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cada CI activo dice qué es, de quién es y en qué etapa está, y se puede buscar y ver cómo era en una fecha.

**Architecture:** Los CIs salen de `catalog_service` a `ci_service`; los responsables viven en `party_service`. Las reglas están en los servicios y valen igual en REST y MCP. El historial se lee de `audit_event`, sin otra tabla.

**Tech Stack:** el del repositorio.

**Spec:** [docs/alcance/alcance-mvp.md](../../alcance/alcance-mvp.md), MVP 2 (US-25 a US-29).

## Decisiones

| Tema | Decisión |
|---|---|
| Etapas | `PLANNED`, `BUILD`, `ACTIVE`, `MAINTENANCE`, `RETIRED`. Un CI nuevo nace en `PLANNED` |
| Transiciones | PLANNED a BUILD, ACTIVE o RETIRED; BUILD a ACTIVE o RETIRED; ACTIVE y MAINTENANCE entre sí o a RETIRED; RETIRED a PLANNED |
| Entrar en `ACTIVE` | Exige dueño vigente. Un CI en `ACTIVE` o `MAINTENANCE` no se queda sin dueño: se reemplaza |
| Datos anteriores | Un CI activo sin dueño sigue activo y aparece como incompleto |
| Responsables | Un titular por función a la vez; un equipo sirve para varias personas. Vigencia `[desde, hasta)` |
| Valores controlados | Fijos en el código y con `CHECK`; cambiarlos es una migración |
| Historial | Sin el actor, que exige el permiso `audit` |

## Global Constraints

- Una revisión de Alembic por cambio, probada de ida y vuelta; ninguna publicada se edita.
- Los valores que faltan son nulos; nunca se inventan.
- `limit` de 1 a 200 y `next_cursor`, como en `/audit-events`.

## Review Focus

- Dos asignaciones de dueño a la vez: solo una queda vigente.
- Activar un CI mientras otro cierra a su dueño: nunca queda activo sin dueño.
- Búsqueda con `%` o `_`: son texto, no comodines.
- `as_of` anterior a la auditoría: error claro, no valores supuestos.
- Migración con estados desconocidos: se detiene antes de tocar el esquema.

### Task 1: Esquema

**Files:** Create `db/alembic/versions/0006_ci_lifecycle.py`, `0007_ci_attributes.py`, `0008_responsibility.py`; Test `tests/integration/test_lifecycle_migration.py`; Modify `db/seed/V2__seed_catalogs_and_examples.sql`

- [x] Prueba: valores conocidos se convierten y dejan evento; uno desconocido detiene la migración, sale en el mensaje y el esquema no cambia; `-x status=OTRO:RETIRED` lo resuelve

### Task 2: Atributos, responsables y ciclo de vida

**Files:** Create `app/services/ci_service.py`, `app/services/party_service.py`, `app/api/v1/cis.py`, `app/api/v1/parties.py`; Test `tests/integration/test_cis.py`

**Interfaces:** `ci_service.create_ci(session, CiInput)`, `update_ci(session, ci_id, CiPatch)`, `get_ci(session, ci_id, as_of=None)`, `search_cis(session, CiFilters)`, `history(session, ci_id, cursor, limit)`; `party_service.create_party`, `list_parties`, `update_party`, `assign(session, ci_id, ResponsibleInput)`, `close(session, ci_id, role, CloseResponsibleRequest)`, `responsibles(session, ci_id, as_of)`

- [x] Pruebas de cada regla de la tabla y de la concurrencia, en rojo y luego en verde

### Task 3: Búsqueda, tool MCP e historial

- [x] `tool_search_cis(filters)` y `GET /cis` devuelven lo mismo para los mismos filtros
- [x] `GET /cis/{id}/history` y `GET /cis/{id}?as_of=`

### Task 4: Documentación

- [x] `docs/inventario.md`, `README.md`, `docs/mcp.md`, `docs/alcance/alcance-mvp.md`, `AGENTS.md`, C4
