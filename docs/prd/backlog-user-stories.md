# PRD de Implementación y Backlog de User Stories — CMDB & Trazabilidad

**Repositorio objetivo:** `github.com/ianache/cmdb`  
**Stack:** MySQL 8.0 (`InnoDB`) · FastAPI · FastMCP  
**Objetivo:** Desglosar en **Épicas**, **User Stories** y **Criterios de Aceptación (AC)** todo el alcance necesario para implementar, verificar y operar el modelo canónico de Configuration Management y Trazabilidad.

---

## 1. Mapa de Épicas

| ID | Épica | Propósito | Fases |
| :--- | :--- | :--- | :--- |
| **EPIC-01** | **Fundación e Infraestructura** | Entorno reproducible con MySQL 8.0, migraciones, CI y gobernanza para Superpowers. | Fase 0 |
| **EPIC-02** | **Catálogos CMDB y CIs** | Gestión de `ci_type`, `ci`, `rel_type` y `rel_role_type` con aridad `{2}` extensible. | Fase 1 |
| **EPIC-03** | **Motor de Relaciones y Vigencia (`REL`)** | Creación atómica, cierre, reemplazo (`supersede_rel`), control temporal e idempotencia. | Fase 1 |
| **EPIC-04** | **Funcionalidades y DAG** | Anclaje `belongs_to` hacia `CI` y descomposición funcional reutilizable (DAG sin ciclos). | Fase 2 |
| **EPIC-05** | **Trazabilidad Ágil y QA** | Gestión de `epic`, `user_story` (atómica), `AC` (`1:N` de US) y `TC` (propiedad de `Functionality`). | Fase 2 |
| **EPIC-06** | **Motor de Análisis de Impacto** | Proyección derivada y deduplicada por `as_of` sobre `REL`, `belongs_to` y DAG. | Fase 3 |
| **EPIC-07** | **Superficie FastMCP y Observabilidad** | Exposición de herramientas/recursos MCP en paridad con REST, errores y logs estructurados. | Fase 3 |

---

## 2. Detalle de User Stories por Épica

### EPIC-01 · Fundación e Infraestructura

#### US-01 · Bootstrap de base de datos MySQL 8.0 y migración inicial
* **Como** desarrollador backend,  
  **quiero** levantar MySQL 8.0 localmente con `docker-compose` y aplicar la migración base `V1__init_cmdb_traceability.sql`,  
  **para** contar con un esquema idéntico al de producción y pruebas de integración.
* **AC-01.1:** `docker compose up -d` inicia MySQL 8.0 con `utf8mb4_0900_ai_ci` y `READ-COMMITTED`.
* **AC-01.2:** La migración crea las tablas de catálogos, `rel`/`rel_role`, `functionality`/`functionality_edge`, `epic`, `user_story`, `acceptance_criteria`, `test_case`, `test_case_ac_trace` e `idempotency_key` sin errores.
* **AC-01.3:** El seed `V2__seed_catalogs_and_examples.sql` carga `Composition`, `Hierarchy` y el ejemplo *Portal Web / Microservice Kilometraje* de forma idempotente.

#### US-02 · Pipeline de CI y contrato base de errores de dominio
* **Como** mantenedor del repositorio,  
  **quiero** un workflow de CI en GitHub Actions que ejecute `pytest` contra MySQL 8.0 y un mapeo centralizado de excepciones de dominio,  
  **para** garantizar que ningún PR rompa las invariantes del modelo.
* **AC-02.1:** El workflow corre en cada PR a `main` usando un servicio `mysql:8.0`.
* **AC-02.2:** Existen excepciones mapeadas para `DOMAIN_ARITY_VIOLATION` (`422`), `DOMAIN_CI_TYPE_MISMATCH` (`409`), `DOMAIN_TEMPORAL_OVERLAP` (`409`), `DOMAIN_DAG_CYCLE_DETECTED` (`409`), `DOMAIN_NOT_FOUND` (`404`) y `CONCURRENCY_DEADLOCK` (`503`).

---

### EPIC-02 · Catálogos CMDB y CIs

#### US-03 · Gestión de tipos de CI (`ci_type`)
* **Como** arquitecto de CMDB,  
  **quiero** crear y listar `ci_type` con `code` único, `name` y `description`,  
  **para** clasificar los elementos de configuración del ecosistema.
* **AC-03.1:** `POST /api/v1/ci-types` crea un registro con `code` único; un duplicado devuelve `409 Conflict`.
* **AC-03.2:** `GET /api/v1/ci-types` lista todos los tipos activos ordenados por `code`.

#### US-04 · Gestión de Configuration Items (`ci`)
* **Como** operador de plataforma,  
  **quiero** registrar, consultar y actualizar CIs asociados a un `ci_type`,  
  **para** mantener el inventario actualizado sobre el que se anclan relaciones y funcionalidades.
* **AC-04.1:** `POST /api/v1/cis` exige un `ci_type_id` existente y un `external_key` único.
* **AC-04.2:** `GET /api/v1/cis/{ci_id}` devuelve `404` si el CI no existe.
* **AC-04.3:** `PATCH /api/v1/cis/{ci_id}` permite actualizar `name` y `status` sin alterar el `external_key`.

#### US-05 · Registro de tipos de relación y roles (`rel_type` + `rel_role_type`)
* **Como** arquitecto de CMDB,  
  **quiero** definir un `rel_type` extensible junto con sus exactamente 2 `rel_role_type` (`role_slot` 1 y 2),  
  **para** soportar relaciones como `Composition`, `Hierarchy` u otras futuras sin cambiar el esquema.
* **AC-05.1:** `POST /api/v1/rel-types` rechaza con `422` (`DOMAIN_ARITY_VIOLATION`) cualquier payload que no incluya exactamente los slots `1` y `2`.
* **AC-05.2:** Cada `rel_role_type` admite uno o varios tipos de CI válidos (`allowed_ci_type_ids`, desde US-30) y almacena `name` y `description`.
* **AC-05.3:** La creación de `rel_type` y sus 2 `rel_role_type` ocurre en una sola transacción.

---

### EPIC-03 · Motor de Relaciones y Vigencia (`REL`)

#### US-06 · Creación atómica de relación (`POST /api/v1/rels`)
* **Como** integrador o agente MCP,  
  **quiero** crear una relación `rel` con `guid` único, `from_date`, `thru_date` opcional y sus 2 `rel_role`,  
  **para** registrar vínculos válidos entre CIs sin estados parciales.
* **AC-06.1:** Se valida que `from_date <= thru_date` cuando `thru_date` no es `NULL`.
* **AC-06.2:** Se valida que para ambos slots el `ci.ci_type_id` esté entre los tipos que admite su rol (`allowed_ci_type_ids`); en caso contrario responde `409` (`DOMAIN_CI_TYPE_MISMATCH`).
* **AC-06.3:** Se exige header `Idempotency-Key`; reenviar la misma llave con igual payload devuelve la respuesta cacheada sin duplicar filas; reenviarla con payload distinto devuelve `409`.

#### US-07 · Cierre de vigencia de una relación (`POST /api/v1/rels/{rel_guid}/close`)
* **Como** operador de cambios,  
  **quiero** cerrar una relación vigente asignándole una fecha `thru_date`,  
  **para** conservar trazabilidad histórica sin eliminar registros.
* **AC-07.1:** No se permite cerrar con `thru_date < from_date`.
* **AC-07.2:** Si el `rel_guid` no existe devuelve `404` (`DOMAIN_NOT_FOUND`).

#### US-08 · Reemplazo atómico de relación (`POST /api/v1/rels/{rel_guid}/supersede`)
* **Como** operador de cambios o agente automatizado,  
  **quiero** cerrar la relación vigente y abrir su sucesora con un nuevo `guid` en una sola transacción bloqueada con `FOR UPDATE`,  
  **para** evitar huecos, solapes temporales o carreras concurrentes.
* **AC-08.1:** Si existe solape temporal activo para el mismo `rel_type` y par de CIs, hace rollback y devuelve `409` (`DOMAIN_TEMPORAL_OVERLAP`).
* **AC-08.2:** Ante `ER_LOCK_DEADLOCK` (`1213`) o `ER_LOCK_WAIT_TIMEOUT` (`1205`) reintenta hasta 3 veces con backoff; si persiste devuelve `503` (`CONCURRENCY_DEADLOCK`).
* **AC-08.3:** En una carrera de dos hilos sobre el mismo `old_guid`, solo uno logra crear la nueva relación activa y el conteo de vigentes queda exactamente en `1`.

#### US-09 · Consulta de relaciones por vigencia (`GET /api/v1/rels`)
* **Como** consumidor REST/MCP,  
  **quiero** consultar relaciones filtrando por `ci_id`, `rel_type_id` y fecha `as_of`,  
  **para** inspeccionar la topología vigente en cualquier instante histórico o actual.
* **AC-09.1:** Si `as_of` no se envía, se evalúa con la fecha/hora actual (UTC).
* **AC-09.2:** Solo retorna relaciones donde `from_date <= as_of` y (`thru_date IS NULL` o `thru_date >= as_of`).

---

### EPIC-04 · Funcionalidades y DAG

#### US-10 · Registro de `Functionality` con anclaje `belongs_to`
* **Como** arquitecto funcional,  
  **quiero** crear una funcionalidad indicando su `anchor_ci_id` (CI de mayor composición acorde a su alcance),  
  **para** establecer la propiedad estructural de la capacidad dentro del ecosistema.
* **AC-10.1:** `anchor_ci_id` es obligatorio y debe existir en `ci`.
* **AC-10.2:** `code` es único en `functionality`.

#### US-11 · Vinculación de subfuncionalidades reutilizables (DAG)
* **Como** arquitecto funcional,  
  **quiero** vincular una funcionalidad padre con una funcionalidad hija mediante `functionality_edge`,  
  **para** descomponer capacidades complejas y reutilizar subfuncionalidades sin crear ciclos.
* **AC-11.1:** Se permiten múltiples padres para una misma subfuncionalidad (estructuras en diamante válidas).
* **AC-11.2:** Se rechazan auto-ciclos (`parent == child`) y ciclos transitivos (`WITH RECURSIVE`) devolviendo `409` (`DOMAIN_DAG_CYCLE_DETECTED`).

#### US-12 · Consulta de ancestros y descendientes en el DAG
* **Como** analista de impacto,  
  **quiero** listar los ancestros o descendientes deduplicados de una funcionalidad,  
  **para** comprender qué capacidades de negocio dependen de una subfuncionalidad técnica.
* **AC-12.1:** En un grafo en diamante, cada funcionalidad aparece exactamente una vez en la respuesta.

---

### EPIC-05 · Trazabilidad Ágil y QA

#### US-13 · Gestión de `Epic`
* **Como** Product Owner,  
  **quiero** registrar y consultar épicas con `external_key` único,  
  **para** agrupar historias de usuario por iniciativa.
* **AC-13.1:** `POST /api/v1/epics` rechaza `external_key` duplicado con `409`.

#### US-14 · Creación atómica de `User Story` y sus `AC`
* **Como** Product Owner,  
  **quiero** crear una `User Story` vinculada a **una y solo una** `Functionality` (y opcionalmente a una `Epic`) junto con sus criterios de aceptación (`AC`),  
  **para** garantizar la trazabilidad desde el requerimiento hacia la capacidad funcional.
* **AC-14.1:** `functionality_id` es obligatorio (`NOT NULL`); no se admite asignar múltiples funcionalidades a una misma `User Story`.
* **AC-14.2:** Cada `AC` se persiste asociado a `user_story_id` (`1:N`).

#### US-15 · Registro de `Test Case` con propiedad en `Functionality`
* **Como** ingeniero de QA,  
  **quiero** registrar un `Test Case` perteneciente a una `Functionality` y vincularlo opcionalmente a uno o más `AC`,  
  **para** mantener el inventario de regresión ligado a la funcionalidad y conservar la evidencia de origen.
* **AC-15.1:** `test_case.functionality_id` es obligatorio (`NOT NULL`).
* **AC-15.2:** Eliminar una `User Story` o un `AC` **no** elimina el `Test Case` ni rompe su vínculo con `Functionality`.
* **AC-15.3:** `GET /api/v1/functionalities/{id}/test-cases` retorna la suite de regresión completa de esa funcionalidad.

---

### EPIC-06 · Motor de Análisis de Impacto

#### US-16 · Cálculo de impacto por cambio de CI (`GET /api/v1/impact/cis/{ci_id}`)
* **Como** gestor de cambios o agente de IA,  
  **quiero** consultar el impacto de modificar un CI en una fecha `as_of` y profundidad máxima `max_depth`,  
  **para** identificar los CIs relacionados, las funcionalidades afectadas (ancladas y ancestros DAG) y los `User Story`/`AC`/`TC` involucrados sin duplicados.
* **AC-16.1:** Solo recorre relaciones `rel` vigentes en `as_of`.
* **AC-16.2:** Deduplica funcionalidades alcanzables por múltiples rutas del DAG (diamantes).
* **AC-16.3:** Devuelve el conteo exacto de `user_stories_count`, `acceptance_criteria_count` y `test_cases_count` por funcionalidad afectada.

---

### EPIC-07 · Superficie FastMCP y Observabilidad

#### US-17 · Exposición de tools FastMCP en paridad con FastAPI
* **Como** agente de IA conectado vía MCP,  
  **quiero** invocar `tool_create_rel_atomic`, `tool_supersede_rel`, `tool_link_functionality_edge`, `tool_create_user_story`, `tool_register_test_case` y `tool_analyze_change_impact`,  
  **para** operar y consultar la CMDB bajo las mismas reglas de dominio que la API REST.
* **AC-17.1:** Ninguna tool duplica lógica de negocio; todas invocan `app/services/*`.
* **AC-17.2:** `tool_analyze_change_impact` devuelve el mismo conjunto de `functionality_id` que `GET /api/v1/impact/cis/{ci_id}` para los mismos parámetros.

#### US-18 · Logs estructurados y trazabilidad de correlación (`request_id`)
* **Como** SRE,  
  **quiero** que cada petición REST e invocación MCP propague un `request_id` en logs JSON estructurados,  
  **para** diagnosticar errores de dominio, latencia de consultas recursivas y contención de bloqueos en MySQL.
* **AC-18.1:** Cada respuesta HTTP incluye el header `X-Request-ID`.
* **AC-18.2:** Los logs incluyen `request_id`, `endpoint`/`tool`, `duration_ms` y `error_code` cuando aplica.