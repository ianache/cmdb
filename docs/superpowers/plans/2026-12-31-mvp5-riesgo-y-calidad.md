# MVP 5: riesgo y calidad Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** La CMDB sirve para gestionar el riesgo de terceros, de datos y de su propia información.

**Architecture:** Contratos y hallazgos son tablas propias ligadas a los CIs. Un activo de información es un CI de un tipo nuevo, como propuso el análisis: así ya tiene dueño, clasificación, historial y carga. Los avisos y los indicadores no se guardan: se calculan con las mismas condiciones SQL que usan los filtros de `GET /cis`, para que cada cifra coincida con la lista que la explica.

**Tech Stack:** el del repositorio, sin dependencias nuevas.

**Spec:** [docs/alcance/alcance-mvp.md](../../alcance/alcance-mvp.md), MVP 5 (US-41 a US-44).

## Decisiones

| Tema | Decisión |
|---|---|
| Certificar o alinearse | Alinearse: sin exportación de evidencia por control |
| Proveedor | Un `party` más, de clase `SUPPLIER` |
| Dueño de un CI | Nunca un proveedor: responde alguien de la organización |
| Activo de información | CI de tipo `INFORMATION_ASSET`; `HANDLES_DATA` une a quien trata los datos (rol 1) con ellos (rol 2). `rel_type.handles_data` marca las relaciones que cuentan |
| Fechas de un contrato | Días completos; el último día incluido sigue vigente. Sin fin, es indefinido |
| Quitar un CI de un contrato | Se cierra el periodo; no se borra |
| CI sin clasificar que trata datos | Se avisa igual que si fuera menor |
| Hallazgos | Los manda la fuente y su estado es el de ella; aquí no se editan |
| Política de cambio | Se aplica a añadir o quitar un CI de un contrato y a las relaciones con datos; no a las fechas del contrato ni a los hallazgos, que son observaciones |
| Población de los indicadores | CIs en `ACTIVE` y `MAINTENANCE` |
| Exactitud | Solo sobre CIs comprobados: verificados alguna vez o con una discrepancia abierta |

## Global Constraints

- Las reglas viven en los servicios y valen igual en REST y MCP.
- Toda escritura pasa por `idempotent_write` y deja su evento.
- La versión anterior sigue funcionando mientras se actualiza el esquema.

## Review Focus

- El enlace de cada indicador devuelve exactamente los CIs que lo bajan, en cada grupo.
- Un contrato que vence hoy, uno vencido y uno que aún no empieza.
- Repetir la carga de hallazgos no los duplica; el mismo hallazgo puede afectar a varios CIs.
- Subir la clasificación de un activo cambia el aviso de los CIs que lo tratan.
- Cambios sobre CIs protegidos que esquiven la referencia de cambio.

### Task 1: Proveedores y contratos (US-41)

**Files:** Create `db/alembic/versions/0018_agreement.py`, `app/services/agreement_service.py`, `app/api/v1/agreements.py`; Modify `party_service.py`, `ci_service.py`; Test `tests/integration/test_agreements.py`

**Interfaces:** `agreement_service.create`, `update`, `search`, `cover`, `uncover`; filtro `covered` en `CiFilters`

- [x] Pruebas en rojo, implementación, verde

### Task 2: Activos de información (US-42)

**Files:** Create `0019_information_asset.py`; Modify `ci_service.py`, `catalog_service.py`, `app/api/v1/cis.py`; Test `tests/integration/test_information.py`

**Interfaces:** `ci_service.information(session, ci_id)`; `data_classification` y `underclassified` en cada CI y como filtro de `GET /cis`

- [x] Pruebas en rojo, implementación, verde

### Task 3: Vulnerabilidades (US-43)

**Files:** Create `0020_finding.py`, `finding_service.py`, `app/api/v1/findings.py`; Test `tests/integration/test_findings.py`

**Interfaces:** `finding_service.report(session, source_code, FindingsInput)`, `search(session, FindingFilters)`

- [x] Pruebas en rojo, implementación, verde

### Task 4: Indicadores (US-44)

**Files:** Create `indicator_service.py`, `app/api/v1/indicators.py`; Test `tests/integration/test_indicators.py`

**Interfaces:** `indicator_service.indicators(session, group_by: "ci_type" | "owner" | None) -> dict`

- [x] Pruebas en rojo, implementación, verde

### Task 5: Documentación

- [x] `docs/riesgo-y-calidad.md`, `README.md`, `docs/mcp.md`, `docs/seguridad.md`, `docs/inventario.md`, `AGENTS.md`, C4
