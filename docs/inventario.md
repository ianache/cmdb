# Inventario: atributos, responsables, ciclo de vida e historial

Cada CI activo dice qué es, de quién es y en qué etapa está. Estas reglas valen igual en REST y MCP.

## Atributos

| Campo | Valores |
|---|---|
| `description` | Texto libre |
| `environment` | `PRODUCTION`, `STAGING`, `TEST`, `DEVELOPMENT` |
| `criticality` | `CRITICAL`, `HIGH`, `MEDIUM`, `LOW` |
| `classification` | `PUBLIC`, `INTERNAL`, `CONFIDENTIAL`, `RESTRICTED` |

Ninguno es obligatorio. Cada CI devuelve en `missing` lo que nadie ha indicado todavía, incluido el dueño, y `GET /cis?incomplete=true` los lista. Un campo nulo en `PATCH` conserva su valor.

## Ciclo de vida

```mermaid
stateDiagram-v2
  [*] --> PLANNED
  PLANNED --> BUILD
  PLANNED --> ACTIVE
  BUILD --> ACTIVE
  ACTIVE --> MAINTENANCE
  MAINTENANCE --> ACTIVE
  PLANNED --> RETIRED
  BUILD --> RETIRED
  ACTIVE --> RETIRED
  MAINTENANCE --> RETIRED
  RETIRED --> PLANNED
```

Un CI nuevo nace en `PLANNED` o `BUILD`. Otra transición responde `409 DOMAIN_INVALID_TRANSITION`.

## Responsables

Un responsable es una persona (`PERSON`), un equipo (`TEAM`) o un [proveedor](riesgo-y-calidad.md#proveedores-y-contratos) (`SUPPLIER`), que no puede ser dueño. Los crea `cmdb-admin` en `/parties`; los asigna `cmdb-editor`.

| Función | Quién es |
|---|---|
| `OWNER` | Dueño: responde por el CI |
| `CUSTODIAN` | Custodio: lo administra |
| `SUPPORT` | Soporte: atiende sus incidentes |

- Cada función tiene un titular a la vez. Asignar otro cierra el periodo del anterior en ese instante.
- Pasar a `ACTIVE` exige dueño: `409 DOMAIN_OWNER_REQUIRED`. En `ACTIVE` y `MAINTENANCE` el dueño se reemplaza, no se quita.
- La fecha puede ser pasada, pero no futura ni anterior al último titular.
- Una persona o equipo con CIs a su cargo no se puede desactivar: `409 DOMAIN_PARTY_IN_USE`. `GET /cis?party_id=` los lista.

```bash
api=http://127.0.0.1:8000/api/v1; auth="Authorization: Bearer $CMDB_TOKEN"
curl -H "$auth" --json '{"kind": "TEAM", "external_key": "equipo-pagos", "name": "Equipo Pagos"}' $api/parties
curl -H "$auth" --json '{"role": "OWNER", "party_id": 1}' $api/cis/1/responsibles
curl -H "$auth" "$api/cis/1/responsibles?as_of=2026-06-30T00:00:00Z"
```

## Búsqueda

`GET /cis` y la tool `tool_search_cis` aceptan los mismos filtros, que se combinan entre sí: `q` (texto en el nombre o la clave), `ci_type`, `status`, `environment`, `criticality`, `classification`, `party_id`, `responsible_role`, `incomplete`, `in_use` (en `ACTIVE` o `MAINTENANCE`), `owned` (con dueño), `overdue` y `discrepant` ([verificación](cambio-y-verificacion.md#verificación)), y `covered`, `agreement_id` y `underclassified` ([riesgo](riesgo-y-calidad.md)). Devuelven hasta `limit` CIs (50 por defecto, 200 como máximo) y `next_cursor` para la página siguiente.

## Historial

- `GET /cis/{id}/history`: cada cambio del CI, de sus responsables y de sus contratos, con su motivo, la clave del cambio y la fuente si vino de una carga. Quién lo hizo está en `/audit-events`, que exige otro permiso. Las verificaciones, discrepancias, emergencias y líneas base sí muestran su autor a quien pueda consultar.
- `GET /cis/{id}?as_of=`: el CI como estaba en esa fecha. Si es anterior a la auditoría responde `409 DOMAIN_HISTORY_UNAVAILABLE`; si el CI no existía, `404`.
- El dueño en una fecha sale de los periodos registrados: corregir uno con fecha pasada cambia también lo que se ve en esa fecha. Su nombre es siempre el actual.

## Actualizar desde el MVP 1

La revisión 0006 convierte `status`, que era texto libre, en una etapa y deja un evento de auditoría por CI convertido. Reconoce los nombres de las etapas y `IN_BUILD`, `PLANIFICADO`, `ACTIVO`, `MANTENIMIENTO` y `RETIRADO`. Si encuentra otro valor, se detiene sin cambiar nada y los lista. Indica qué significa cada uno y repite:

```bash
uv run alembic -x status=INACTIVE:RETIRED -x "status=En revisión:BUILD" upgrade head
uv run python -m app.db.grants cmdb_app
```

Los CIs que ya estaban activos siguen activos aunque no tengan dueño; aparecen como incompletos.

Cambios para los clientes de la API: `POST /cis` ya no crea CIs activos ni acepta estados libres, y las respuestas de CI traen campos nuevos.
