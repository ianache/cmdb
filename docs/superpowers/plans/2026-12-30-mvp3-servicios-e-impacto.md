# MVP 3: servicios e impacto Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** El impacto de un cambio llega al servicio y a la oferta que recibe el usuario.

**Architecture:** Los servicios son CIs de tipos marcados con `is_service`; las ofertas tienen su tabla. El impacto recorre las relaciones por niveles en Python, siguiendo la dirección de cada tipo de relación, y guarda de dónde vino cada CI para dar la ruta.

**Tech Stack:** el del repositorio.

**Spec:** [docs/alcance/alcance-mvp.md](../../alcance/alcance-mvp.md), MVP 3 (US-30 a US-34).

## Decisiones

| Tema | Decisión |
|---|---|
| Varios tipos por rol | Sí. Una tabla `rel_role_allowed_type`; se añaden tipos a un rol, no se quitan |
| Nombres | Conceptos de CSDM con nombres propios. Son datos del catálogo, no código |
| Columna `allowed_ci_type_id` | Deja de usarse y admite nulos; se elimina en otra entrega |
| Dirección | `BOTH`, `TO_SLOT_1` o `TO_SLOT_2`: a qué rol llega el impacto. Los tipos existentes quedan en `BOTH` |
| Catálogo de servicios | Tipos y relaciones se crean en la migración, porque producción no usa la semilla |
| Oferta | Nivel de servicio obligatorio: disponibilidad, horario y minutos de resolución |

## Global Constraints

- Toda relación conserva exactamente dos roles.
- El impacto no se guarda; se calcula en cada consulta.
- REST y MCP usan la misma función.

## Review Focus

- Ciclos y rombos: cada CI sale una vez, con la ruta más corta.
- Impacto en una fecha pasada: un CI retirado hoy, pero activo entonces, sí aparece.
- Un CI retirado no aparece ni deja pasar el impacto.
- Una base que ya tiene un tipo con el mismo código que el catálogo nuevo.
- Una relación creada a la vez que se amplían los tipos de su rol.

### Task 1: Varios tipos por rol y dirección (US-30, US-33)

**Files:** Create `db/alembic/versions/0009_rel_role_allowed_type.py`, `0010_impact_direction.py`; Modify `app/services/catalog_service.py`, `app/services/rel_service.py`, `app/api/v1/catalogs.py`, `app/schemas.py`; Test `tests/integration/test_services.py`

**Interfaces:** `RelRoleTypeInput.allowed_ci_type_ids: list[Id]`, `RelTypeInput.impact_direction`, `catalog_service.update_rel_type(session, rel_type_id, RelTypePatch)`

- [x] Pruebas en rojo, implementación, verde

### Task 2: Servicios y ofertas (US-31, US-32)

**Files:** Create `db/alembic/versions/0011_service_model.py`, `0012_service_offering.py`, `app/services/offering_service.py`, `app/api/v1/offerings.py`

**Interfaces:** `offering_service.create_offering`, `update_offering`, `list_offerings`, `service_catalog`

- [x] Pruebas en rojo, implementación, verde

### Task 3: Impacto con dirección, servicios y ruta (US-33, US-34)

**Files:** Modify `app/services/impact_service.py`, `app/services/ci_service.py`

**Interfaces:** `ci_service.stages(session, ci_ids, as_of) -> dict[int, str]`; la respuesta de impacto añade `services`

- [x] Pruebas en rojo, implementación, verde

### Task 4: Documentación

- [x] `docs/servicios.md`, `README.md`, `docs/mcp.md`, `AGENTS.md`, C4, semilla de ejemplo
