# Alcance de los próximos MVP de la CMDB

29 dic 2026

Cinco MVP cierran las 17 brechas del [análisis de best practices](analisis-brechas.md). El MVP 1 puede empezar sin esperar ninguna decisión.

## Orden y cobertura

```mermaid
flowchart LR
  M1["<b>MVP 1</b><br/>Identidad y roles<br/>Auditoría<br/>Operación segura"] --> M2["<b>MVP 2</b><br/>Atributos del CI<br/>Responsables<br/>Ciclo de vida<br/>Búsqueda e historial"]
  M2 --> M3["<b>MVP 3</b><br/>Roles multitipo<br/>Servicios y ofertas<br/>Impacto con dirección"]
  M2 --> M4["<b>MVP 4</b><br/>Cambios enlazados<br/>Carga y conciliación<br/>Verificación<br/>Líneas base"]
  M4 --> M5["<b>MVP 5</b><br/>Proveedores<br/>Datos y riesgos<br/>Indicadores"]
```

La fase 1 del análisis se divide en dos MVP para que la auditoría ya funcione cuando se carguen los datos nuevos.

| MVP | Resultado para quien lo usa | Brechas que cierra | Historias |
| --- | --- | --- | --- |
| 1. Identidad y auditoría | Se sabe quién escribió cada dato y por qué | 1, 2, 12 | US-19 a US-24 |
| 2. Inventario gobernado | Todo CI activo tiene responsable y se puede encontrar | 3, 4, 5, 6 | US-25 a US-29 |
| 3. Servicios e impacto | Un cambio muestra los servicios que afecta | 7, 8, 9 | US-30 a US-34 |
| 4. Cambio y verificación | El registro se compara con la realidad y con una foto anterior | 10, 11, 13, 14 | US-35 a US-40 |
| 5. Riesgo y calidad | Se ven proveedores, vulnerabilidades y la salud de los datos | 15, 16, 17 | US-41 a US-44 |

La numeración continúa el backlog actual, que termina en US-18. La brecha 2 empieza a cerrarse en el MVP 1; su parte histórica se completa con US-29 (CI) y US-39 (anclaje y DAG).

## MVP 1 · Identidad y auditoría

Ninguna escritura queda anónima, ni por REST ni por MCP.

| Historia | Alcance | Se acepta cuando | Brecha |
| --- | --- | --- | --- |
| US-19 Autenticación | Tokens OIDC en REST, con emisor y audiencia configurables | Sin token válido responde `401`; se validan firma, emisor, audiencia y expiración | 1 |
| US-20 Roles | Lector, editor, administrador de catálogos y auditor | Una prueba por rol y endpoint; lo no permitido responde `403` | 1 |
| US-21 Identidad en MCP | El servidor MCP actúa con una identidad configurada y sus roles | Sin identidad, el servidor no arranca; cada escritura registra ese actor | 1, 2 |
| US-22 Auditoría de escrituras | `audit_event` con actor, objeto, valor anterior y nuevo, motivo y `request_id` | Se guarda en la misma transacción; un reintento idempotente no la duplica; la cuenta de la aplicación no puede modificarla ni borrarla | 2 |
| US-23 Consulta de auditoría | Filtros por objeto, actor y fechas | Solo la leen auditor y administrador | 2 |
| US-24 Operación segura | Sin credenciales por defecto; copia y restauración documentadas | Sin `DATABASE_URL` la aplicación no arranca; se restaura una copia en una base vacía y se comprueban los datos | 12 |

**Fuera de alcance:** pantalla de usuarios, permisos por CI y firma criptográfica de la auditoría.

**Límite:** lo escrito antes de este MVP no tendrá autor.

## MVP 2 · Inventario gobernado

Cada CI activo dice qué es, de quién es y en qué etapa está.

| Historia | Alcance | Se acepta cuando | Brecha |
| --- | --- | --- | --- |
| US-25 Atributos del CI | Descripción, entorno, criticidad y clasificación con valores controlados | Los CIs existentes quedan marcados como incompletos, sin valores inventados | 4 |
| US-26 Responsables | Personas y equipos; dueño, custodio y soporte con vigencia | Un CI no pasa a activo sin dueño; se consulta quién lo era en una fecha | 3 |
| US-27 Ciclo de vida | Etapas y transiciones permitidas en lugar de texto libre | Una transición no permitida responde `409`; la migración se detiene y lista los valores que no sabe convertir | 6 |
| US-28 Listado y búsqueda | `GET /cis` con filtros y paginación; tool MCP equivalente | REST y MCP devuelven el mismo resultado para los mismos filtros | 5 |
| US-29 Historial del CI | Cambios del CI y su estado en una fecha | `as_of` devuelve los valores vigentes desde que existe auditoría | 2 |

**Fuera de alcance:** atributos libres por tipo de CI, carga masiva e interfaz web.

## MVP 3 · Servicios e impacto

El impacto deja de ser una lista de componentes y llega al servicio que recibe el usuario.

| Historia | Alcance | Se acepta cuando | Brecha |
| --- | --- | --- | --- |
| US-30 Varios tipos por rol | Un rol admite una lista de tipos de CI | Las relaciones existentes siguen válidas y cada relación conserva dos roles | 7 |
| US-31 Modelo de servicios | Aplicación de negocio, servicio de negocio, instancia de servicio y servicio de tecnología, con sus relaciones | Un ejemplo completo va del servicio de negocio a su base de datos | 8 |
| US-32 Ofertas y catálogo | Oferta con nivel de servicio y estado de publicación | El catálogo muestra solo ofertas publicadas de servicios activos | 8 |
| US-33 Dirección del impacto | Cada tipo de relación declara hacia dónde se propaga | Con dirección definida, cambiar un consumidor no marca a su proveedor; los tipos actuales conservan el recorrido en ambos sentidos hasta que se configuren | 9 |
| US-34 Impacto en servicios | La respuesta añade servicios, ofertas y la ruta que los une | Los CIs retirados no aparecen; REST y MCP coinciden | 8, 9 |

**Fuera de alcance:** portal de solicitudes, medición de niveles de servicio y descubrimiento automático de dependencias.

## MVP 4 · Cambio y verificación

La CMDB puede demostrar que coincide con la realidad y explicar por qué cambió.

| Historia | Alcance | Se acepta cuando | Brecha |
| --- | --- | --- | --- |
| US-35 Referencia de cambio | Clave del cambio externo en cada escritura que la exija, según entorno y criticidad | Sin referencia responde `422`; una emergencia se acepta y queda pendiente de regularizar | 10 |
| US-36 Carga con origen | Carga masiva desde archivo, con fuente y clave de origen | Repetir la carga no duplica CIs; un modo de prueba muestra el resultado sin escribir | 14 |
| US-37 Conciliación | Prioridad entre fuentes por atributo | Un conflicto crea una discrepancia y no pisa el dato de mayor prioridad | 14 |
| US-38 Verificación | Fecha, autor y resultado; plazo según criticidad | Se listan los CIs vencidos; cada discrepancia se cierra con una resolución | 11 |
| US-39 Topología por fecha | Vigencia en el DAG de funcionalidades y en su anclaje | El impacto con `as_of` usa relaciones, anclajes y DAG de esa fecha | 2 |
| US-40 Líneas base | Foto inmutable de un conjunto de CIs y relaciones | Se compara con otra foto o con el estado actual y se listan altas, bajas y cambios | 13 |

**Fuera de alcance:** flujo de aprobación de cambios, agentes de descubrimiento y conectores a nubes concretas.

## MVP 5 · Riesgo y calidad

La CMDB pasa a servir para gestionar riesgo de terceros, de datos y de su propia información.

| Historia | Alcance | Se acepta cuando | Brecha |
| --- | --- | --- | --- |
| US-41 Proveedores y contratos | Acuerdo con proveedor, vigencia y CIs cubiertos | Se listan los contratos por vencer y los CIs críticos sin acuerdo | 15 |
| US-42 Activos de información | Qué datos trata cada CI y con qué clasificación | Se avisa si un CI tiene una clasificación menor que la de los datos que trata | 16 |
| US-43 Vulnerabilidades | Referencias a hallazgos externos, con severidad y estado | Se consultan los hallazgos abiertos por CI y responsable | 16 |
| US-44 Indicadores | Completitud, exactitud y vigencia por tipo y responsable | Cada indicador publica su fórmula y enlaza los CIs que lo bajan | 17 |

**Fuera de alcance:** escaneo de vulnerabilidades, gestión de compras y matriz de riesgos.

## Decisiones que cambian el alcance

El alcance supone las recomendaciones del análisis. Ninguna decisión bloquea los MVP 1 y 2.

| Decisión | Supuesto usado | Si se decide otra cosa | Hace falta para |
| --- | --- | --- | --- |
| Proveedor de identidad | Cualquiera compatible con OIDC | Sin OIDC, cambia US-19 | Conectar el MVP 1 a usuarios reales |
| Varios tipos de CI por rol | Sí; cambia una regla del núcleo | Sale US-30 y US-31 necesita un tipo de relación por cada par | Empezar el MVP 3 |
| CSDM literal o adaptado | Conceptos con nombres propios | Cambian los nombres y el catálogo de US-31 | Empezar el MVP 3 |
| Cambios aquí o referenciados | Referenciados | US-35 crece hasta ser un MVP propio | Empezar el MVP 4 |
| Certificar o alinearse | Alinearse | Se añade una historia de exportación de evidencia por control | Cerrar el MVP 5 |

## Condiciones comunes de cierre

- Esquema con revisiones nuevas de Alembic, probadas de ida y vuelta.
- Las reglas viven en los servicios y valen igual en REST y MCP.
- Pruebas de integración contra MySQL 8.0 en verde.
- Documentación y diagramas C4 al día.
- La organización define las políticas que cada MVP aplica: roles, clasificación, plazos de verificación y retención.
