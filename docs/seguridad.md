# Acceso, auditoría y copias de seguridad

## Configuración

La API no arranca si falta alguna variable obligatoria.

| Variable | Obligatoria | Uso |
|---|---|---|
| `DATABASE_URL` | Sí | Cuenta de la aplicación, limitada con `app.db.grants` |
| `OIDC_ISSUER` | Sí | Emisor de los tokens, igual que en su campo `iss`. Con HTTPS, salvo en `127.0.0.1` |
| `OIDC_AUDIENCE` | Sí | Identificador de esta API en el campo `aud` |
| `OIDC_JWKS_URL` | No | Claves de firma; si falta, se descubren desde el emisor |
| `OIDC_ROLES_CLAIM` | No | Campo con los roles; por defecto `roles`. Admite rutas con puntos, como `realm_access.roles` |
| `MIGRATION_DATABASE_URL` | Para migraciones, permisos y copias | Cuenta propietaria. No la configures en el servidor de la API |
| `MCP_ACTOR`, `MCP_ROLES` | Para el servidor MCP | Su identidad: ver [mcp.md](mcp.md) |

Sirve cualquier proveedor OIDC que emita tokens de acceso JWT con firma asimétrica. La API no emite tokens ni guarda usuarios.

## Roles

El proveedor debe incluir en el token uno o varios de estos roles. Los demás se ignoran, y un token sin ninguno no puede ni consultar.

| Rol | Consultar | Escribir CIs, relaciones, funcionalidades y trazabilidad | Crear tipos de CI y de relación | Leer la auditoría |
|---|---|---|---|---|
| `cmdb-reader` | Sí | | | |
| `cmdb-editor` | Sí | Sí | | |
| `cmdb-admin` | Sí | Sí | Sí | Sí |
| `cmdb-auditor` | Sí | | | Sí |

| Respuesta | Significa |
|---|---|
| `401 UNAUTHENTICATED` | Falta el token, caducó o no es de este emisor |
| `403 FORBIDDEN` | El rol no lo permite |
| `503 AUTH_UNAVAILABLE` | El proveedor no responde y no hay claves conocidas; se puede reintentar |

Solo `/docs`, `/redoc` y `/openapi.json` son públicos. Quitar un rol surte efecto cuando caduca el token: usa tokens de vida corta. Pon la API detrás de un proxy con HTTPS.

## Auditoría

Cada escritura guarda un evento en `audit_event`, dentro de su misma transacción: quién (`actor`, el `sub` del token), cuándo, por qué canal (`REST` o `MCP`), sobre qué objeto, valores anteriores y nuevos, motivo y `request_id`, el mismo de los logs.

- El motivo es opcional: cabecera `X-Change-Reason` en REST o argumento `reason` en MCP, hasta 500 caracteres.
- Reemplazar una relación deja dos eventos: el cierre de la anterior y el alta de la nueva.
- Un reintento con la misma `Idempotency-Key` no repite el evento. Otro usuario no puede reutilizar esa clave; tampoco se reconocen las claves guardadas antes de la revisión 0005, que responden `409`.
- Se consulta con `GET /api/v1/audit-events`, del más reciente al más antiguo; `next_cursor` da la página siguiente.

La cuenta de la aplicación puede leer y añadir eventos, no cambiarlos ni borrarlos. La cuenta propietaria sí puede, así que guarda sus credenciales aparte.

**Límites:** lo escrito antes de la revisión 0005, y lo que se cargue directamente en la base (como `db/seed/`), no tiene evento. Las consultas y los intentos rechazados quedan solo en los logs.

## Cuentas de base de datos

```bash
uv run alembic upgrade head
uv run python -m app.db.grants cmdb_app
```

`grants` retira **todos** los permisos y roles de esa cuenta, también en otras bases, y le da solo los que la aplicación usa. Debe ser una cuenta dedicada. Repítelo tras cada migración.

## Copia y restauración

Necesitan el cliente de MySQL 8.0 y `MIGRATION_DATABASE_URL`.

```bash
uv run python -m scripts.backup dump cmdb-2026-12-29.sql.gz
uv run python -m scripts.backup restore cmdb-2026-12-29.sql.gz cmdb_restaurada
```

`restore` crea la base si no existe y se niega a escribir en una con tablas. Antes de tocar el servidor comprueba que la copia esté completa, y al terminar muestra las filas de cada tabla. Para volver a producción, apunta `MIGRATION_DATABASE_URL` y `DATABASE_URL` a la base restaurada, ejecuta `app.db.grants` y arranca la API.

La copia contiene todos los datos, incluida la auditoría, sin cifrar: guárdala cifrada y fuera del servidor. Este repositorio no programa las copias. Decide su frecuencia y retención, y ensaya una restauración con regularidad.
