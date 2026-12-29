from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.db.session import get_db

_KEY = {"alias": "Idempotency-Key", "min_length": 8, "max_length": 128}

Db = Annotated[Session, Depends(get_db)]
RequiredKey = Annotated[str, Header(**_KEY)]
OptionalKey = Annotated[str | None, Header(**_KEY)]
