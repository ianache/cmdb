# PRD / ReqSpec — Backend de Configuration Management & Trazabilidad

Stack objetivo: MySQL 8.0 · FastAPI · FastMCP.

## Invariantes principales
- `REQ-DOM-01`: Modelo canónico `rel`, `rel_type`, `rel_role_type`, `rel_role`.
- `REQ-DOM-02`: Catálogos extensibles (`Composition` y `Hierarchy` como ejemplos).
- `REQ-DOM-03`: Aridad `{2}` en `rel_role_type` y `rel_role`.
- `REQ-DOM-04`: `ci.ci_type_id` está entre los tipos que admite su rol (`rel_role_allowed_type`).
- `REQ-DOM-05`: Vigencia temporal en `rel` (`guid`, `from_date`, `thru_date` nullable, `from_date <= thru_date`).
- `REQ-DOM-06`: `functionality.anchor_ci_id` como `belongs_to` de mayor composición.
- `REQ-DOM-07`: `functionality_edge` como DAG reutilizable sin ciclos.
- `REQ-DOM-08`: `user_story` pertenece a 1 y solo 1 `functionality`.
- `REQ-DOM-09`: `acceptance_criteria` cuelgan de `user_story` (`1:N`).
- `REQ-DOM-10`: `test_case` pertenece a `functionality` con trazabilidad opcional `N:M` a `acceptance_criteria`.
- `REQ-DOM-11`: Evaluación de impacto derivada y deduplicada por `as_of`.
