# AGENTS.md — github.com/ianache/cmdb

## Dominio e invariantes no negociables
- **Modelo canónico de relaciones:** `rel` + `rel_role` (slots `{1, 2}`) + `rel_role_type` + `rel_type`. Prohibido crear atajos directos `ci <-> rel_type`.
- **Catálogo extensible:** `Composition` y `Hierarchy` son ejemplos de `rel_type`, no tipos cerrados ni entidades separadas.
- **Integridad de roles:** En toda transacción de escritura, `ci.ci_type_id` debe estar en `rel_role_allowed_type` para su rol. A un rol se le añaden tipos, no se le quitan. `rel_role_type.allowed_ci_type_id` ya no se usa.
- **Ciclo de vida del CI:** `ci.status` solo cambia por `ci_service.TRANSITIONS`; `ACTIVE` exige un `OWNER` vigente en `ci_responsibility` y no lo pierde. Toda escritura sobre responsables bloquea antes la fila del CI.
- **Vigencia temporal:** `rel.guid` único; `from_date` obligatorio; `thru_date` nullable (`from_date <= thru_date`); `supersede_rel` debe bloquear con `FOR UPDATE` y operar en una sola TX.
- **Anclaje y DAG funcional:** `functionality.anchor_ci_id` representa el `belongs_to` de mayor composición; `functionality_edge` es un DAG reutilizable (sin ciclos en ninguna fecha). Ambos tienen periodos, que incluyen su inicio y no su fin; `anchor_ci_id` es siempre el actual.
- **Cambio:** Toda escritura que afecte a un CI llama a `change_service.check` con su estado antes y después, con el CI bloqueado.
- **Procedencia:** Los valores de un CI se escriben con `ci_service.write_ci` o `insert_ci`, que registran su fuente y cierran las discrepancias resueltas. El CI se bloquea antes que sus discrepancias.
- **Datos:** Un activo de información es un CI; las relaciones con `rel_type.handles_data` dicen qué CIs lo tratan (rol 1).
- **Indicadores y avisos:** Se calculan con las condiciones de `ci_service._FLAGS`, las mismas de `GET /cis`; no se guardan. El enlace de un indicador debe listar justo los CIs que lo bajan.
- **Trazabilidad ágil/QA:** `user_story` -> exactamente 1 `functionality`; `acceptance_criteria` -> 1 `user_story`; `test_case` -> propiedad principal en `functionality` con trazabilidad opcional `N:M` a `acceptance_criteria`.
- **Impacto:** Sigue `rel_type.impact_direction` y no atraviesa CIs retirados. Siempre derivado y deduplicado por `as_of` (sin persistir atajos de `impact_to` como fuente de verdad).

## Reglas de implementación
- No duplicar lógica de negocio en routers FastAPI ni en tools FastMCP: ambos delegan a `app/services/`.
- Toda escritura mutante soporta `Idempotency-Key` y mapea errores a los códigos de dominio acordados.
- Ejecutar `pytest` contra MySQL 8.0 antes de cerrar PR-1 en adelante.

- Toda escritura pasa por `idempotent_write` con un `WriteContext` y registra su evento con `audit_service.record` en la misma transacción; si no, se revierte.
- Toda ruta declara su permiso (`Editor`, `CatalogAdmin` o `require(...)`) y se añade a la tabla de `tests/integration/test_auth.py`. Toda tool MCP lo declara en `@tool(...)`.
- Las tools MCP actúan como `_caller()`: la persona del token por HTTP, o la identidad configurada por stdio.
- Los cambios del realm van en `deploy/keycloak/cmdb-realm.json` y se prueban con `tests/e2e`.
- Sin valores por defecto para credenciales ni para la configuración de acceso: ver `docs/seguridad.md`.

## Base de datos
- Todo cambio de esquema es una revisión nueva de Alembic (`uv run alembic revision -m "..."`). Nunca edites una publicada: ver `docs/database.md`.
- `audit_event`, `ci_verification`, `baseline` y `baseline_item` solo admiten inserciones.
