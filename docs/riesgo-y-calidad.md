# Riesgo y calidad

La CMDB muestra qué contratos cubren cada CI, qué datos trata, qué hallazgos tiene abiertos y cuánto se puede confiar en su información. Estas reglas valen igual en REST y MCP.

Los ejemplos usan estas variables y esta función:

```bash
api=http://127.0.0.1:8000/api/v1; auth="Authorization: Bearer $CMDB_TOKEN"
id() { curl -s -H "$auth" "$api/$1" | jq --arg code "$2" '.[] | select(.code == $code) | .id'; }
```

## Proveedores y contratos

Un proveedor es un responsable más, de clase `SUPPLIER`; lo crea `cmdb-admin`. Puede dar soporte a un CI o custodiarlo, pero no ser su dueño: responde alguien de la organización.

```bash
curl -H "$auth" --json '{"kind": "SUPPLIER", "external_key": "acme", "name": "ACME"}' $api/parties
curl -H "$auth" $api/agreements --json \
  '{"code": "CT-2027-01", "name": "Soporte de base de datos", "supplier_id": 2, "start_date": "2027-01-01", "end_date": "2027-12-31"}'
curl -H "$auth" --json '{"ci_ids": [1, 2]}' $api/agreements/1/cis
curl -X POST -H "$auth" $api/agreements/1/cis/2/close
```

| Para ver | Consulta |
|---|---|
| Contratos que vencen en 60 días | `GET /agreements?expires_within_days=60` |
| CIs críticos en uso sin contrato vigente | `GET /cis?criticality=CRITICAL&in_use=true&covered=false` |
| CIs de un contrato | `GET /cis?agreement_id=1` |
| Contratos de un CI | `GET /agreements?ci_id=1` |

- Las fechas son días completos en UTC y el último incluido sigue vigente. Sin `end_date`, el contrato es indefinido.
- Para renovar o terminar antes, cambia `end_date` con `PATCH`. Un contrato con fecha de fin no vuelve a ser indefinido: registra otro.
- Un CI cuenta como cubierto solo si algún contrato suyo está vigente hoy.
- Un proveedor con contratos sin vencer no se puede desactivar.
- Añadir o quitar un CI protegido exige [referencia de cambio](cambio-y-verificacion.md#referencia-de-cambio). Cambiar las fechas del contrato, no.

## Activos de información

Un conjunto de datos es un CI de tipo `INFORMATION_ASSET`, con dueño, clasificación, etapa e historial como los demás ([inventario.md](inventario.md)). La relación `HANDLES_DATA` une a quien trata los datos, en el rol 1, con los datos, en el rol 2.

La migración permite en el rol 1 los tipos de CI que ya existían. Añade los que crees después, como `cmdb-admin`:

```bash
curl -X PATCH -H "$auth" --json "{\"roles\": [{\"role_slot\": 1, \"add_ci_type_ids\": [$(id ci-types DATABASE)]}]}" \
  "$api/rel-types/$(id rel-types HANDLES_DATA)"
```

`GET /cis/{id}/information` lista los datos que trata un CI. Además, cada CI devuelve:

| Campo | Contenido |
|---|---|
| `data_classification` | La clasificación más alta de los datos que trata ahora |
| `underclassified` | `true` si la clasificación del CI es menor, o si no tiene |

`GET /cis?underclassified=true` lista los avisos. El orden es `PUBLIC`, `INTERNAL`, `CONFIDENTIAL`, `RESTRICTED`.

- El aviso no impide ninguna escritura.
- No cuentan los datos retirados, los que no tienen clasificación ni los CIs retirados.
- Solo cuenta quien trata los datos directamente: si una base de datos los guarda, relaciona también el servidor que la aloja cuando corresponda.
- Con `as_of`, los dos campos salen de las relaciones y las clasificaciones de esa fecha.
- Un tipo de relación tuyo cuenta igual si lo creas con `handles_data: true`, con los datos en el rol 2.

## Vulnerabilidades

La CMDB no escanea: guarda lo que informan tus herramientas, registradas como [fuentes](cambio-y-verificacion.md#carga-desde-archivo). `MANUAL` no sirve; para lo que encuentre una persona, crea otra fuente.

```bash
curl -H "$auth" $api/sources/ESCANER/findings --json '{"items": [{
  "finding_key": "F-881", "ci_key": "srv-01", "title": "OpenSSL sin actualizar",
  "severity": "HIGH", "status": "OPEN", "reference": "CVE-2026-0001", "url": "https://escaner.example/F-881"}]}'
curl -H "$auth" "$api/findings?ci_id=1"
curl -H "$auth" "$api/findings?party_id=1&responsible_role=OWNER&severity=CRITICAL"
```

- El CI se indica con `ci_id`, o con `ci_key`: su clave en la fuente o, si no tiene, su `external_key`.
- `severity` es `CRITICAL`, `HIGH`, `MEDIUM` o `LOW`; `status`, `OPEN`, `ACCEPTED` (riesgo aceptado), `FIXED` o `FALSE_POSITIVE`.
- Un envío de hasta 1000 hallazgos entra entero o no entra. Repetirlo no los duplica: cada uno se reconoce por su clave, su fuente y su CI.
- El estado es el de la herramienta y no se edita aquí. **Lo que deja de informar no se cierra solo:** envíalo como `FIXED`. `last_reported_at` ayuda a encontrar los olvidados.
- `GET /findings` muestra los abiertos; con `open=false`, los demás.
- No exige referencia de cambio, porque no cambia el CI.

## Indicadores

`GET /indicators` mide los CIs en `ACTIVE` y `MAINTENANCE`; `group_by=ci_type` y `group_by=owner` añaden el detalle.

| Indicador | Fórmula |
|---|---|
| `completeness` | CIs sin nada en `missing` / CIs en uso |
| `accuracy` | CIs sin discrepancias abiertas / CIs en uso comprobados |
| `currency` | CIs con la verificación al día / CIs en uso |

Un CI está comprobado si se verificó alguna vez o tiene una discrepancia abierta. Los demás no cuentan en `accuracy`, porque nadie sabe si son exactos: con pocas comprobaciones, el porcentaje dice poco. Mira siempre `denominator`.

Cada indicador incluye su fórmula y, en `failing_cis`, el enlace a los CIs que lo bajan. `percent` se redondea hacia abajo y es nulo si no hay nada que medir. Nada se guarda: es siempre el valor de ahora.

## Actualizar desde el MVP 4

```bash
uv run alembic upgrade head
uv run python -m app.db.grants cmdb_app
```

- La versión anterior sigue funcionando sobre el esquema nuevo, pero no aplica las reglas de proveedores: permite uno como dueño y desactivarlo con contratos.
- **Si ya tenías un tipo `INFORMATION_ASSET` o `HANDLES_DATA`,** se conserva como estaba y la migración lo avisa. En el segundo caso, crea otro tipo de relación con `handles_data: true`.
- Al volver a la versión anterior se borran los contratos y los hallazgos, los proveedores quedan como equipos y tus tipos de relación pierden `handles_data`.
