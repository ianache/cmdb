# Brechas de la CMDB frente a ITIL 4, CSDM, ISO 20000 e ISO 27001

29 dic 2026

El núcleo resuelve bien relaciones, historia e impacto. Le falta lo que convierte un grafo de CIs en una CMDB gobernada: responsables, control de cambios, auditoría, verificación y servicios.

## Lo que ya cubre el núcleo

| Práctica | Qué hay en `main` |
| --- | --- |
| Identificación de CIs | `ci` con tipo y `external_key` única |
| Modelo extensible | Tipos de CI y de relación como catálogos, con dos roles por relación y tipos permitidos por rol |
| Historia de relaciones | `from_date`, `thru_date`, cierre y reemplazo atómico; consulta `as_of` |
| Análisis de impacto | CIs, funcionalidades, historias, criterios y pruebas afectados en una fecha |
| Trazabilidad de requisitos | Épica, historia, criterio de aceptación y caso de prueba ligados a la funcionalidad |
| Integridad de escritura | Transacciones, bloqueo e idempotencia |

La historia cubre solo las relaciones. `PATCH /cis/{id}` sobrescribe `name` y `status` sin guardar el valor anterior.

## Brechas y prioridad

Hay 17 brechas; las cinco críticas van primero porque sin ellas ningún dato de la CMDB sirve como evidencia. La prioridad es un criterio propio, no la asigna ninguna norma.

| # | Brecha | Estado actual | Quién lo pide | Prioridad |
| --- | --- | --- | --- | --- |
| 1 | Sin autenticación ni roles | Cualquiera que alcance la API puede escribir | ISO 27001 A.5.15, A.5.18, A.8.3 | Crítica |
| 2 | Sin auditoría de cambios | Ni las tablas ni los logs guardan quién ni por qué; `as_of` no reconstruye el CI, su anclaje ni el DAG | ISO 20000 8.2.6 · ISO 27001 A.8.15 · ITIL 4 | Crítica |
| 3 | CI sin responsable | `ci` no tiene dueño ni grupo de soporte | ISO 27001 A.5.9 · CSDM Foundation | Crítica |
| 4 | CI con datos mínimos | Faltan descripción, entorno, criticidad y clasificación | ISO 20000 8.2.6 · ISO 27001 A.5.12 | Crítica |
| 5 | Inventario no consultable | Solo existe `GET /cis/{id}`; no hay listado ni búsqueda, tampoco por MCP | ISO 20000 8.2.6 · ISO 27001 A.5.9 | Crítica |
| 6 | Ciclo de vida sin control | `status` es texto libre, sin valores ni transiciones | CSDM · ISO 20000 8.2.6 | Alta |
| 7 | Un solo tipo de CI por rol | `uq_rrt_rel_slot` obliga a crear un tipo de relación por cada par de tipos | CSDM | Alta |
| 8 | Sin servicios ni catálogo | No hay servicio de negocio, oferta ni instancia de servicio | ITIL 4 · CSDM · ISO 20000 8.2.4 | Alta |
| 9 | Impacto sin dirección | Recorre cada relación en ambos sentidos y sobrestima el alcance | ITIL 4 · ISO 20000 8.5.1 | Alta |
| 10 | Cambios sin enlazar | Una relación se cierra o reemplaza sin referencia a un cambio aprobado | ISO 20000 8.5.1 · ISO 27001 A.8.32 | Alta |
| 11 | Sin verificación | No hay fecha de última verificación ni registro de discrepancias | ISO 20000 8.2.6 · ISO 27001 A.8.9 · ITIL 4 | Alta |
| 12 | Operación sin asegurar | Credenciales de desarrollo por defecto en el código; sin plan de copias de seguridad | ISO 27001 A.8.9, A.8.13 | Alta |
| 13 | Sin líneas base | No se puede congelar y comparar una configuración | ISO 20000 8.5.3 · ISO 27001 A.8.9 | Media |
| 14 | Sin origen ni reconciliación | No se sabe qué fuente informó cada dato; no hay carga masiva | ITIL 4 | Media |
| 15 | Sin proveedores ni contratos | No hay forma de ligar un CI a su proveedor o acuerdo | ISO 20000 8.3 · ISO 27001 A.5.19, A.5.23 | Media |
| 16 | Sin activos de información ni vulnerabilidades | El modelo solo ve componentes técnicos | ISO 27001 A.5.9, A.8.8 · CSDM | Media |
| 17 | Sin indicadores de calidad | No se mide completitud, exactitud ni vigencia | ITIL 4 | Media |

## Cambios al modelo de datos

Casi todo se añade alrededor del núcleo con revisiones nuevas de Alembic. Solo la brecha 7 modifica una regla canónica.

| Pieza | Contenido propuesto | Brechas |
| --- | --- | --- |
| Columnas nuevas en `ci` | Descripción, entorno, criticidad, clasificación, etapa y estado de ciclo de vida, `last_verified_at` | 4, 6, 11 |
| `party` y `ci_responsibility` | Personas y equipos; dueño, custodio y soporte por CI, con vigencia | 3 |
| `audit_event` | Actor, acción, objeto, valor anterior y nuevo, motivo, `request_id`; solo inserción | 2 |
| `rel_role_allowed_type` | Varios tipos de CI permitidos por rol; la relación sigue teniendo dos roles | 7 |
| `rel_type.impact_direction` | Hacia el rol 1, hacia el rol 2, ambos o ninguno | 9 |
| Tipos de CI de servicio | Servicio de negocio, instancia de servicio, servicio de tecnología y aplicación de negocio, como datos de catálogo | 8 |
| `service_offering` | Oferta, compromiso de nivel de servicio y estado de publicación | 8 |
| `change_ref` | Clave del cambio en la herramienta externa, ligada a los CIs y relaciones que tocó | 10 |
| `baseline` y `baseline_item` | Foto con nombre de un conjunto de CIs y relaciones | 13 |
| `data_source` y `discrepancy` | Origen de cada CI, clave en la fuente y diferencias por resolver | 11, 14 |
| `agreement` | Proveedor, contrato, vigencia y CIs cubiertos | 15 |
| `vulnerability_ref` y tipo «activo de información» | Hallazgos externos por CI; datos que cada CI trata | 16 |

`functionality` ya describe qué hace el software. La capacidad de negocio de CSDM debe enlazarse a ella, no duplicarla.

## Plan por fases

```mermaid
flowchart LR
  F1["<b>1. Control y evidencia</b><br/>Acceso por rol<br/>Auditoría de cada escritura<br/>Responsable y atributos del CI<br/>Inventario consultable"] --> F2["<b>2. Modelo de servicios</b><br/>Varios tipos de CI por rol<br/>Servicios, ofertas y catálogo<br/>Impacto con dirección"]
  F1 --> F3["<b>3. Cambio y verificación</b><br/>Cambios enlazados a CIs<br/>Líneas base<br/>Verificación y discrepancias<br/>Origen y reconciliación"]
  F2 --> F4["<b>4. Riesgo y mejora</b><br/>Proveedores y contratos<br/>Activos de información<br/>Vulnerabilidades<br/>Indicadores de calidad"]
  F3 --> F4
```

La fase 1 es requisito de todas: cada registro que se cree después nace con autor, responsable y rastro.

| Fase | Brechas | Se cierra cuando |
| --- | --- | --- |
| 1. Control y evidencia | 1 a 6, 12 | Ninguna escritura es anónima, todo CI activo tiene responsable y existe una restauración probada |
| 2. Modelo de servicios | 7, 8, 9 | El impacto de un CI responde qué servicios y ofertas afecta |
| 3. Cambio y verificación | 10, 11, 13, 14 | Cada cambio en producción cita su referencia y hay una verificación completa registrada |
| 4. Riesgo y mejora | 15, 16, 17 | Hay un tablero de calidad y cada proveedor crítico está ligado a sus CIs |

## Lo que el software no resuelve

ISO 20000-1 e ISO 27001 certifican un sistema de gestión, no una herramienta. La CMDB aporta evidencia; esto lo define la organización:

- **Alcance y política:** qué servicios y tipos de CI entran, y con qué nivel de detalle.
- **Roles:** un responsable de la práctica de configuración y un dueño por tipo de CI.
- **Calendario de verificación:** frecuencia por criticidad y plazo para resolver discrepancias.
- **Política de cambios:** qué CIs exigen un cambio aprobado y cómo se tratan las emergencias.
- **Esquema de clasificación:** niveles de información y reglas de acceso de cada uno.
- **Retención:** cuánto se guardan auditoría y líneas base.

## Decisiones abiertas

1. **¿Un rol puede admitir varios tipos de CI?** Recomendado: sí. Sin eso, el modelo de servicios multiplica los tipos de relación. Cambia una regla del núcleo.
2. **¿Los cambios se gestionan aquí o se referencian?** Recomendado: referenciarlos desde la herramienta que ya se use, para no construir un ITSM.
3. **¿El objetivo es certificar o alinearse?** Recomendado: alinearse primero; las fases 1 y 3 producen la mayor parte de la evidencia.
4. **¿Se adopta CSDM literalmente?** Recomendado: adoptar sus conceptos con nombres propios, porque sus tablas son de ServiceNow.
5. **¿Qué proveedor de identidad se usará?** Hace falta para diseñar el acceso de la fase 1.

## Fuentes y límites

El estado actual sale del código de [ianache/cmdb](https://github.com/ianache/cmdb), rama `main`, commit `eb38e85`. Las normas ISO y la guía ITIL 4 son de pago: se consultaron resúmenes de terceros. Antes de una auditoría hay que contrastar las cláusulas con el texto oficial.

- **CSDM 5:** [modelo conceptual de ServiceNow](https://www.servicenow.com/docs/r/servicenow-platform/common-service-data-model-csdm/csdm-conceptual-model.html) y [tablas por dominio, foro de la comunidad](https://www.servicenow.com/community/common-service-data-model-forum/top-features-of-csdm-5-what-you-need-to-know/td-p/3294791)
- **ISO/IEC 20000-1:2018:** [análisis de brechas de Alcumus](https://irp-cdn.multiscreensite.com/31f14a43/files/uploaded/Alcumus%20ISOQAR%20ISO%2020000-1%20Gap%20Analysis.pdf) y [cláusulas 4 a 10 según Glocert](https://glocert.com/resources/guides/iso-20000-1-requirements-explained/)
- **ISO/IEC 27001:2022:** [A.5.9](https://www.upguard.com/compliance/iso-27001/5-9), [A.8.9](https://www.upguard.com/compliance/iso-27001/8-9.md) y [A.8.15](https://www.isms.online/iso-27001/annex-a-2022/8-15-logging-2022/). De los demás controles solo se confirmó el [título](https://www.isms.online/iso-27001/annex-a-2022/8-9-configuration-management-2022/)
- **ITIL 4:** [resumen de la práctica por ManageEngine](https://www.manageengine.com/products/service-desk/itsm/what-is-configuration-management.html)
