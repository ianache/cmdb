# Cambio y verificación

La CMDB puede explicar por qué cambió cada CI y demostrar que coincide con la realidad. Estas reglas valen igual en REST y MCP.

Los ejemplos usan estas variables:

```bash
api=http://127.0.0.1:8000/api/v1; auth="Authorization: Bearer $CMDB_TOKEN"
```

## Referencia de cambio

Los cambios se gestionan en tu herramienta. Aquí cada escritura puede llevar su clave: cabecera `X-Change-Ref` en REST o argumento `change_ref` en MCP. La CMDB la guarda, pero no comprueba que exista.

La política dice qué CIs la exigen, según su entorno y su criticidad. **De inicio no la exige ninguno.** Actívala como `cmdb-admin`:

```bash
curl -X PATCH -H "$auth" $api/change-policy --json \
  '{"rules": [{"environment": "PRODUCTION", "criticality": "CRITICAL", "required": true}]}'
```

- Sin clave, la escritura responde `422 DOMAIN_CHANGE_REF_REQUIRED`.
- Cuenta el CI antes y después del cambio: bajar su criticidad también la exige.
- Alcanza a sus atributos, etapa, responsables, relaciones, ofertas, contratos que lo cubren, funcionalidades ancladas, cargas y discrepancias aceptadas. No alcanza al DAG de funcionalidades ni a la trazabilidad.
- Un CI sin entorno o sin criticidad no la exige. `GET /cis?incomplete=true` lista los que tienen datos sin rellenar.

**Emergencias.** Con `X-Change-Emergency: true` (`emergency` en MCP) la escritura se acepta sin clave y queda pendiente:

```bash
curl -H "$auth" "$api/emergency-changes?pending=true"
curl -H "$auth" --json '{"change_ref": "CHG-1234"}' $api/emergency-changes/1/regularize
```

`GET /audit-events?change_ref=CHG-1234` muestra todo lo que tocó ese cambio, también lo regularizado después.

## Carga desde archivo

Un administrador registra la fuente una vez; cualquier editor puede cargar desde ella:

```bash
curl -H "$auth" --json '{"code": "ESCANER", "name": "Escáner de red", "priority": 50}' $api/sources
uv run python -m scripts.load_cis servidores.csv --source ESCANER --dry-run
uv run python -m scripts.load_cis servidores.csv --source ESCANER
```

El archivo es un CSV en UTF-8 o Windows-1252, separado por comas, punto y coma o tabuladores. La primera línea nombra las columnas. `source_key`, `ci_type` (código del tipo) y `name` son obligatorias; `external_key`, `description`, `environment`, `criticality` y `classification`, opcionales.

- `--dry-run` hace la carga de verdad y la deshace: dice qué crearía, qué cambiaría, los conflictos y las filas erróneas. Si hay alguna errónea, termina con código 1.
- Cada lote de hasta 1000 filas entra entero o no entra. Un archivo mayor se parte en lotes: si uno falla, los anteriores quedan cargados. Corrige y repite el archivo.
- Un CI se reconoce por su clave en la fuente. La primera vez, por `external_key`, que si falta es la clave de la fuente.
- Si la fuente cambia la clave de un CI y `external_key` sigue igual, el CI es el mismo y toma la clave nueva.
- Dos claves que solo difieren en acentos no se distinguen: la segunda se rechaza.
- `--change-ref` y `--emergency` hacen lo mismo que en la API.
- Una celda vacía no borra nada.
- La carga no cambia la etapa. Los CIs nuevos nacen en `PLANNED`.

Otras herramientas pueden enviar JSON a `POST /sources/{code}/loads`.

## Conciliación entre fuentes

Cada valor recuerda de qué fuente vino (`GET /cis/{id}/sources`). Lo escrito a mano cuenta como la fuente `MANUAL`.

| Al cargar un valor distinto del registrado | Resultado |
|---|---|
| No había valor, o era de la misma fuente | Se escribe |
| Era de una fuente con menos prioridad | Se escribe |
| Era de una fuente con igual o más prioridad | Se conserva y queda una discrepancia |

El número más bajo gana; por defecto todas tienen 100. `attribute_priorities` cambia la prioridad para un atributo:

```bash
curl -X PATCH -H "$auth" --json '{"attribute_priorities": {"environment": 10}}' $api/sources/ESCANER
```

Una persona siempre puede corregir un valor con `PATCH /cis/{id}`; pasa a ser `MANUAL`. Una fuente con más prioridad lo cambiará en su siguiente carga.

## Verificación

Verificar es comparar un CI con la realidad y anotar el resultado:

```bash
curl -H "$auth" --json '{"result": "MATCH"}' $api/cis/1/verifications
curl -H "$auth" $api/cis/1/verifications --json \
  '{"result": "MISMATCH", "differences": [{"attribute": "environment", "found": "STAGING"}]}'
curl -H "$auth" "$api/cis?overdue=true"
```

Cada verificación vale un plazo según la criticidad: 30 días en `CRITICAL`, 90 en `HIGH`, 180 en `MEDIUM` y 365 en `LOW` o sin criticidad. Se cambia con `PATCH /verification-policy`. Un CI en `ACTIVE` o `MAINTENANCE` está vencido (`overdue`) si pasó el plazo o si nadie lo ha verificado nunca.

`other` anota una diferencia que ningún atributo recoge.

## Discrepancias

`GET /discrepancies` lista las abiertas, vengan de una carga o de una verificación. Cada una se cierra con una resolución y una nota:

| `resolution` | Significa |
|---|---|
| `ACCEPT` | El valor encontrado es el correcto y se escribe en el CI |
| `KEEP` | El valor registrado es el correcto. Repetir la misma carga no la vuelve a abrir |
| `FIXED` | Se corrigió de otra forma |

Si los valores llegan a coincidir se cierra sola, como `MATCHED`.

```bash
curl -H "$auth" --json '{"resolution": "KEEP", "note": "Confirmado con el equipo"}' $api/discrepancies/1/resolve
```

## Topología por fecha

El DAG de funcionalidades y sus anclajes tienen periodos, como las relaciones. `GET /impact/cis/{id}?as_of=` usa las relaciones, los anclajes y el DAG de esa fecha; `/ancestors` y `/descendants` también aceptan `as_of`.

```bash
curl -X PATCH -H "$auth" --json '{"anchor_ci_id": 2, "from_date": "2026-06-01T00:00:00Z"}' $api/functionalities/1
curl -H "$auth" --json '{}' $api/functionalities/1/edges/2/close
```

- Las fechas pueden ser pasadas, no futuras; si faltan, es ahora.
- Una funcionalidad nueva sin `from_date` está anclada desde siempre y aparece también en fechas pasadas.
- Una arista con fecha pasada se rechaza si formaría un ciclo con otras posteriores a esa fecha, aunque no coincidan entre sí.

## Líneas base

Una línea base es una foto de un conjunto de CIs, sus responsables y las relaciones entre ellos. La cuenta de la aplicación no puede modificarla.

```bash
curl -H "$auth" $api/baselines --json \
  '{"code": "PROD-2027-01", "name": "Producción, enero", "filters": {"environment": "PRODUCTION"}}'
curl -H "$auth" $api/baselines/1/comparison              # con el estado actual
curl -H "$auth" "$api/baselines/1/comparison?against=2"  # con otra foto
```

El conjunto se elige con `filters`, los de [búsqueda](inventario.md#búsqueda) hasta `incomplete`, o con `ci_ids`; hasta 10 000 CIs. La respuesta separa altas (`added`), bajas (`removed`) y cambios (`changed`).

- Un CI retirado cuenta como baja.
- Contra el estado actual, un CI que ya no cumple el filtro aparece como cambio, no como baja.
- Entre dos fotos solo se comparan los CIs que contienen. Usa el mismo alcance en ambas.

## Actualizar desde el MVP 3

```bash
uv run alembic upgrade head
uv run python -m app.db.grants cmdb_app
```

- La versión anterior sigue funcionando sobre el esquema nuevo, pero no aplica la política de cambio ni anota de dónde viene cada valor. No actives la política ni cargues archivos hasta haber parado todas sus instancias.
- Todos los CIs en uso aparecen como vencidos hasta su primera verificación.
- Las aristas del DAG que ya existían valen desde que se registraron: en fechas anteriores ya no aparecen. Los anclajes valen también hacia atrás.
