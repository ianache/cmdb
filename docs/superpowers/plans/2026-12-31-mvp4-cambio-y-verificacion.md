# MVP 4: cambio y verificación Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** La CMDB demuestra que coincide con la realidad y explica por qué cambió.

**Architecture:** Cada escritura lleva la clave del cambio en su contexto; un servicio decide, con una tabla de política, si los CIs que toca la exigen. Cargas y verificaciones comparan valores con el registro y dejan discrepancias. El DAG y los anclajes tienen periodos. Las líneas base son copias que la cuenta de la aplicación no puede modificar.

**Tech Stack:** el del repositorio, sin dependencias nuevas.

**Spec:** [docs/alcance/alcance-mvp.md](../../alcance/alcance-mvp.md), MVP 4 (US-35 a US-40).

## Decisiones

| Tema | Decisión |
|---|---|
| Cambios | Se gestionan fuera. Aquí se guarda la clave, sin comprobar que exista en la otra herramienta |
| Política de cambio | Tabla entorno × criticidad. Al actualizar no exige nada: la organización la activa |
| CI que entra o sale de la política | Se mira antes y después del cambio, para que bajar la criticidad no la esquive |
| Emergencia | Se acepta sin clave y queda en una lista hasta que alguien le ponga una |
| Carga | JSON en la API y un script para CSV. Todo o nada por lote; el modo de prueba ejecuta lo mismo y lo deshace |
| Etapa del CI en una carga | No se carga: tiene sus propias reglas |
| Prioridad | Por fuente, y por atributo si hace falta. Lo escrito a mano es la fuente `MANUAL`. En empate se conserva el valor actual |
| Valor vacío en una carga | Significa «no sé», no borra |
| CI nunca verificado | Vencido, si está en uso |
| Anclaje sin fecha de inicio | Vale desde siempre, como hasta ahora |
| Línea base | Se compara por CI; uno retirado cuenta como baja |

## Global Constraints

- Las reglas viven en los servicios y valen igual en REST y MCP.
- Toda escritura pasa por `idempotent_write` y deja su evento.
- La versión anterior sigue funcionando mientras se actualiza el esquema.

## Review Focus

- Esquivar la política: bajar la criticidad, cerrar una relación, aceptar una discrepancia o cargar desde archivo.
- Repetir una carga con un conflicto ya resuelto no lo vuelve a abrir.
- Dos cargas a la vez sobre los mismos CIs.
- Impacto en una fecha pasada con anclaje y DAG distintos de los actuales, y en las bases ya existentes.
- Una línea base tomada mientras se escriben relaciones.

### Task 1: Referencia de cambio (US-35)

**Files:** Create `db/alembic/versions/0013_change_reference.py`, `app/services/change_service.py`, `app/api/v1/changes.py`; Modify `app/domain/context.py`, `app/api/deps.py`, `app/mcp_server.py`, `audit_service.py` y los servicios que escriben sobre CIs; Test `tests/integration/test_changes.py`

**Interfaces:** `WriteContext.change_ref: str | None`, `WriteContext.emergency: bool`; `change_service.check(session, *states: dict) -> None`, con `id`, `environment` y `criticality` en cada estado

- [x] Pruebas en rojo, implementación, verde

### Task 2: Topología por fecha (US-39)

**Files:** Create `0014_topology_validity.py`; Modify `functionality_service.py`, `impact_service.py`; Test `tests/integration/test_topology.py`

**Interfaces:** `functionality_service.reanchor`, `close_edge`, `ancestors(..., as_of)`, `descendants(..., as_of)`

- [x] Pruebas en rojo, implementación, verde

### Task 3: Carga y conciliación (US-36, US-37)

**Files:** Create `0015_sources.py`, `provenance_service.py`, `load_service.py`, `app/api/v1/sources.py`, `scripts/load_cis.py`; Test `tests/integration/test_loads.py`

**Interfaces:** `load_service.load(session, source_code, LoadInput) -> dict`; `provenance_service.written(session, ci_id, changes, source_id)`; `app.db.tx.rehearse(operation, context)`

- [x] Pruebas en rojo, implementación, verde

### Task 4: Verificación (US-38)

**Files:** Create `0016_verification.py`, `verification_service.py`, `app/api/v1/verifications.py`; Test `tests/integration/test_verifications.py`

**Interfaces:** `verification_service.verify`, `resolve`, `discrepancies`; filtro `overdue` en `CiFilters`

- [x] Pruebas en rojo, implementación, verde

### Task 5: Líneas base (US-40)

**Files:** Create `0017_baseline.py`, `baseline_service.py`, `app/api/v1/baselines.py`; Test `tests/integration/test_baselines.py`

**Interfaces:** `baseline_service.take`, `compare(session, baseline_id, against: int | None)`

- [x] Pruebas en rojo, implementación, verde

### Task 6: Documentación

- [x] `docs/cambio-y-verificacion.md`, `README.md`, `docs/mcp.md`, `docs/seguridad.md`, `docs/inventario.md`, `AGENTS.md`, C4
