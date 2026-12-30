# Versionado de la base de datos

El esquema se gestiona con [Alembic](https://alembic.sqlalchemy.org/). Las revisiones están en `db/alembic/versions/` y la base guarda cuál tiene aplicada en la tabla `alembic_version`.

## Comandos

Usan `MIGRATION_DATABASE_URL`, la cuenta propietaria del esquema; si falta, `DATABASE_URL`. La aplicación usa otra cuenta, sin permiso para cambiar el esquema ni la auditoría ([seguridad.md](seguridad.md)).

Tras cada migración, ejecuta `uv run python -m app.db.grants cmdb_app`: una tabla nueva no es accesible hasta entonces.

| Para | Comando |
|---|---|
| Crear o actualizar el esquema | `uv run alembic upgrade head` |
| Ver la versión aplicada | `uv run alembic current` |
| Ver el historial | `uv run alembic history` |
| Generar el SQL para revisarlo, sin ejecutarlo | `uv run alembic upgrade head --sql` |
| Deshacer la última revisión (desarrollo) | `uv run alembic downgrade -1` |

## Base creada antes de usar Alembic

Si la base se creó con `db/migrations/V1__init_cmdb_traceability.sql` tal como se publicó primero, márcala en la revisión 0001 y actualízala; los datos se conservan:

```bash
uv run alembic stamp 0001
uv run alembic upgrade head
```

Si se creó con una versión intermedia de la rama de desarrollo (ya tiene `dag_lock`), recréala con `docker compose down -v`.

## Cómo cambiar el esquema

1. Crea la revisión: `uv run alembic revision --rev-id 0006 -m "descripcion corta"`.
2. Escribe `upgrade()` y `downgrade()` a mano. Los servicios usan SQL y no hay modelos ORM, así que no hay autogeneración.
3. Pruébala: `uv run alembic upgrade head`, `downgrade -1` y `upgrade head` otra vez.
4. Añade su checksum a `tests/unit/test_migrations.py` (`sha256sum <archivo>`) y actualiza la lista de revisiones de esa prueba.

## Reglas

- **Una revisión publicada no se edita.** La prueba de checksums falla si alguien lo hace. Esto incluye `V1__init_cmdb_traceability.sql`, que la revisión 0001 ejecuta.
- **Un cambio por revisión.** MySQL confirma cada sentencia DDL al momento: si una revisión falla a la mitad, no se revierte.
- **Historial lineal.** Si dos ramas crean la misma versión, la segunda debe rebasar su `down_revision`.
- **Migrar antes de desplegar**, como paso aparte y seguido de `app.db.grants`; la aplicación no migra al arrancar.
- **Cambios incompatibles en dos entregas:** primero añadir, desplegar el código que usa lo nuevo y después quitar lo viejo.
- **En producción, corregir hacia adelante** con una revisión nueva. `downgrade` borra datos.
- **Datos de ejemplo aparte:** `db/seed/` no forma parte del historial.
