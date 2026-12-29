import logging

from alembic import context
from sqlalchemy import create_engine

from app.config import optional, required

# The owner account. The one the application runs with cannot change the schema.
url = optional("MIGRATION_DATABASE_URL") or required("DATABASE_URL")

logging.basicConfig(level=logging.WARNING, format="%(message)s")
logging.getLogger("alembic").setLevel(logging.INFO)

# No target_metadata: the services use SQL, so revisions are written by hand.
if context.is_offline_mode():
    context.configure(url=url, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with create_engine(url).connect() as connection:
        context.configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()
