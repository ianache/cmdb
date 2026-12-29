from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.exceptions import NotFoundError


def require_row(session: Session, table: str, row_id: int, lock: bool = False) -> dict:
    """`table` is always a literal from the calling service, never user input."""
    suffix = " FOR UPDATE" if lock else ""
    row = session.execute(text(f"SELECT * FROM {table} WHERE id = :id{suffix}"), {"id": row_id}).mappings().first()
    if not row:
        raise NotFoundError(f"{table} id={row_id} not found")
    return dict(row)


def insert(session: Session, sql: str, **params) -> int:
    return session.execute(text(sql), params).lastrowid
