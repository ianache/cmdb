# Acceso, auditoría y copias de seguridad

## Configuración

La API no arranca si falta alguna variable obligatoria.

| Variable | Obligatoria | Uso |
|---|---|---|
| `DATABASE_URL` | Sí | Cuenta de la aplicación, limitada con `app.db.grants` |
| `OIDC_ISSUER` | Sí | Emisor de los tokens, igual que en su campo `iss`. Con HTTPS, salvo en `127.0.0.1` y `localhost` |
| `OIDC_AUDIENCE` | Sí | Identificador de esta API en el campo `aud` |
| `OIDC_JWKS_URL` | No | Claves de firma; si falta, se descubren desde el emisor |
| `OIDC_ROLES_CLAIM` | No | Campo con los roles; por defecto `roles`. Admite rutas con puntos, como `realm_access.roles` |
| `MIGRATION_DATABASE_URL` | Para migraciones, permisos y copias | Cuenta propietaria. No la configures en el servidor de la API |
| `MCP_AUDIENCE` | Para el servidor MCP por HTTP | Su identificador en el campo `aud`. Distinto al de la API, para que un token de una no sirva en la otra |
| `MCP_PUBLIC_URL` | Para el servidor MCP por HTTP | Dirección con la que lo ven los clientes, sin `/mcp` |
| `MCP_ACTOR`, `MCP_ROLES` | Para el servidor MCP por stdio | Su identidad: ver [mcp.md](mcp.md) |

Sirve cualquier proveedor OIDC que emita tokens de acceso JWT con firma asimétrica. La API no emite tokens ni guarda usuarios.

## Keycloak

`docker compose` levanta Keycloak 26 en `http://localhost:8080` e importa el realm `cmdb` de [`deploy/keycloak/cmdb-realm.json`](../deploy/keycloak/cmdb-realm.json):

| Qué | Contenido |
|---|---|
| Roles | Los cuatro de la tabla de abajo |
| Cliente `cmdb-cli` | `scripts/login.py`: tokens de una hora para la API y el MCP |
| Cliente `cmdb-agent` | Agentes de IA: OAuth con PKCE, tokens de cinco minutos solo para el MCP |
| Usuarios de desarrollo | `dev-reader`, `dev-editor`, `dev-admin` y `dev-auditor`, uno por rol |

- **Base de datos:** Keycloak usa el mismo servidor MySQL que la CMDB, con su propia base `keycloak` y su propia cuenta. Ninguna de las dos cuentas ve la base de la otra.
- **Usuarios y roles:** se crean en la [consola](http://localhost:8080/admin), en el realm `cmdb`. Asigna uno de los roles `cmdb-*` a cada usuario.
- **Cambios en el realm:** el archivo solo se importa si el realm no existe. En una instalación en uso, haz el cambio en la consola.
- **Cortar el acceso:** los agentes renuevan su sesión sin volver a pedir la contraseña. Para cortarla, desactiva el usuario en la consola.
- **Copias:** `scripts.backup` copia la base de `MIGRATION_DATABASE_URL`. Para copiar también usuarios y roles, repítelo con esa dirección terminada en `/keycloak`. Para recuperarlos, restaura esa copia con el nombre `keycloak`, con esa base vacía y antes de arrancar Keycloak.

**Solo para desarrollo:** usa HTTP y publica sus puertos solo en esta máquina. En producción pon Keycloak detrás de HTTPS, cambia `KC_HOSTNAME` y `OIDC_ISSUER`, y elimina los usuarios `dev-*` y el administrador inicial.

### Añadir Keycloak a una instalación anterior

Si los datos son de prueba, borra `.env`, ejecuta `docker compose down -v` y repite el arranque del [README](../README.md).

Para conservarlos:

1. Guarda tu `.env` con otro nombre, ejecuta `python3 scripts/dev_env.py` y vuelve a poner en el nuevo tus valores de `MYSQL_ROOT_PASSWORD`, `MYSQL_PASSWORD`, `DATABASE_URL` y `MIGRATION_DATABASE_URL`.
2. Carga las variables con `set -a; . ./.env; set +a`.
3. Crea la base de Keycloak y arranca el resto:

```bash
docker compose up -d --wait mysql
docker compose exec mysql bash /docker-entrypoint-initdb.d/10-keycloak.sh
docker compose up -d --wait
```

## Roles

El proveedor debe incluir en el token uno o varios de estos roles. Los demás se ignoran, y un token sin ninguno no puede ni consultar.

| Rol | Consultar | Escribir CIs, ofertas, relaciones, funcionalidades, trazabilidad, cargas, verificaciones, líneas base, contratos y hallazgos | Crear y configurar tipos de CI y de relación, personas, equipos, proveedores, fuentes y políticas | Leer la auditoría |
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
- La clave del cambio y si fue una emergencia también quedan en el evento: [cambio-y-verificacion.md](cambio-y-verificacion.md#referencia-de-cambio).
- Reemplazar una relación deja dos eventos: el cierre de la anterior y el alta de la nueva.
- Un reintento con la misma `Idempotency-Key` no repite el evento. Otro usuario no puede reutilizar esa clave; tampoco se reconocen las claves guardadas antes de la revisión 0005, que responden `409`.
- Se consulta con `GET /api/v1/audit-events`, del más reciente al más antiguo; `next_cursor` da la página siguiente.

La cuenta de la aplicación puede leer y añadir eventos, verificaciones y líneas base, no cambiarlos ni borrarlos. La cuenta propietaria sí puede, así que guarda sus credenciales aparte.

**Límites:** lo escrito antes de la revisión 0005, lo que se cargue directamente en la base (como `db/seed/`) y los tipos del modelo de servicios que crea la revisión 0011 no tienen evento. Las consultas y los intentos rechazados quedan solo en los logs.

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
