# Servicios, ofertas e impacto

Un cambio en un componente se sigue hasta el servicio y la oferta que recibe el usuario.

## Modelo

```mermaid
flowchart LR
  O["Oferta<br/>nivel de servicio"] --- S["Servicio de negocio<br/>BUSINESS_SERVICE"]
  S -->|DELIVERED_BY| I["Instancia de servicio<br/>SERVICE_INSTANCE"]
  I -->|INSTANCE_OF| A["Aplicación de negocio<br/>BUSINESS_APPLICATION"]
  I -->|SUPPORTED_BY| T["Servicio de tecnología<br/>TECHNOLOGY_SERVICE"]
  I -->|SUPPORTED_BY| C["Componentes<br/>base de datos, microservicio…"]
```

Los servicios son CIs: tienen dueño, etapa, relaciones e historial como los demás ([inventario.md](inventario.md)). La migración crea estos tipos y relaciones. Son datos del catálogo, así que puedes añadir los tuyos; `is_service: true` al crear un tipo de CI lo marca como servicio.

`SUPPORTED_BY` solo admite al principio servicios de tecnología. Añade tus tipos de componente a su rol 2, como `cmdb-admin`:

```bash
api=http://127.0.0.1:8000/api/v1; auth="Authorization: Bearer $CMDB_TOKEN"
id() { curl -s -H "$auth" "$api/$1" | jq --arg code "$2" '.[] | select(.code == $code) | .id'; }
curl -X PATCH -H "$auth" -H "Idempotency-Key: $(date +%s)-$RANDOM" \
  --json "{\"roles\": [{\"role_slot\": 2, \"add_ci_type_ids\": [$(id ci-types DATABASE)]}]}" \
  "$api/rel-types/$(id rel-types SUPPORTED_BY)"
```

## Varios tipos de CI por rol

Cada rol de un tipo de relación admite una lista de tipos de CI, `allowed_ci_type_ids`. Se pueden añadir tipos, pero no quitarlos: así las relaciones que ya existen siguen siendo válidas. Una relación conserva siempre dos roles.

## Dirección del impacto

`impact_direction` dice a qué rol llega un cambio en el otro:

| Valor | Un cambio en | Afecta a |
|---|---|---|
| `TO_SLOT_1` | El CI del rol 2 | El del rol 1 |
| `TO_SLOT_2` | El CI del rol 1 | El del rol 2 |
| `BOTH` | Cualquiera | El otro |

Los tipos de relación que ya tenías quedan en `BOTH`, como hasta ahora, hasta que los configures. En una dependencia con el consumidor en el rol 1 y el proveedor en el rol 2 conviene `TO_SLOT_1`, para que cambiar un consumidor no marque a su proveedor.

```bash
curl -X PATCH -H "$auth" -H "Idempotency-Key: $(date +%s)-$RANDOM" \
  --json '{"impact_direction": "TO_SLOT_1"}' "$api/rel-types/$(id rel-types DEPENDENCY)"
```

## Ofertas y catálogo

Una oferta pertenece a un servicio y lleva su nivel: disponibilidad (porcentaje), horario de soporte y minutos de resolución. Nace en `DRAFT` y pasa a `PUBLISHED` o `RETIRED`.

`GET /service-catalog` muestra solo las ofertas publicadas de servicios en `ACTIVE`. `GET /offerings` las muestra todas.

## Impacto

`GET /impact/cis/{id}` y la tool `tool_analyze_change_impact` devuelven lo mismo:

| Campo | Contenido |
|---|---|
| `impacted_ci_ids` | CIs afectados, incluido el que cambia |
| `services` | Servicios afectados, con la ruta más corta desde el CI que cambia (`path`) y sus ofertas publicadas |
| `impacts` | Funcionalidades, historias, criterios y casos de prueba afectados |

Los CIs retirados no aparecen ni transmiten el impacto, salvo el CI consultado. Con `as_of` cuentan las relaciones y las etapas de esa fecha; las ofertas y la dirección son siempre las actuales.

## Actualizar desde el MVP 2

```bash
uv run alembic upgrade head
uv run python -m app.db.grants cmdb_app
```

**Si ya tenías un tipo con uno de estos códigos,** se conserva tal como estaba y la migración lo avisa. Los tipos de CI de servicio solo se marcan como servicio. En un tipo de relación, revisa qué hay en cada rol: si el rol 1 es el que depende, añade los tipos de CI que falten y pon `TO_SLOT_1`; si es al revés, crea otro tipo de relación con otro código.

**Cambio para los clientes de la API:** en `/rel-types`, `allowed_ci_type_id` pasa a ser la lista `allowed_ci_type_ids`.
