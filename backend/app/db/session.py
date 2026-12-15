from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.errors import ApiError


def database(request: Request) -> Iterator[Session]:
    engine = request.app.state.engine
    if engine is None:
        raise ApiError(503, "DATABASE_NOT_READY", "Start the local demo database first.")
    with Session(engine) as session:
        yield session


Database = Annotated[Session, Depends(database)]
