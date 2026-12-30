from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import required

# The isolation level is set here so it holds whatever the server default is.
engine = create_engine(required("DATABASE_URL"), pool_pre_ping=True, isolation_level="READ COMMITTED")
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

# Queries get connections that refuse to write, so app/db/tx.py, which audits, is the only way in.
read_engine = create_engine(
    engine.url,
    pool_pre_ping=True,
    isolation_level="READ COMMITTED",
    connect_args={"init_command": "SET SESSION TRANSACTION READ ONLY"},
)
ReadSession = sessionmaker(bind=read_engine, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    with ReadSession() as session:
        yield session
