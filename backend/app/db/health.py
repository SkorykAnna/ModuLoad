from typing import Any

from sqlalchemy import Engine, create_engine, event, text

from app.config import Settings

SCHEMA_REVISION = "0023_custody_sources"


def build_engine(settings: Settings) -> Engine | None:
    if settings.database_url is None:
        return None
    # Managed poolers may reject startup options; hosted mode sets the timeout per session.
    connect_args: dict[str, object] = (
        {"connect_timeout": 10}
        if settings.hosted
        else {"connect_timeout": 2, "options": "-c statement_timeout=2000"}
    )
    engine = create_engine(
        settings.database_url.get_secret_value(),
        connect_args=connect_args,
        pool_pre_ping=True,
        pool_size=2,
        max_overflow=0,
        pool_timeout=2,
        hide_parameters=True,
    )
    if settings.hosted:

        @event.listens_for(engine, "connect")
        def statement_timeout(connection: Any, _record: Any) -> None:
            with connection.cursor() as cursor:
                cursor.execute("SET statement_timeout = 5000")
            connection.commit()

    return engine


def check_database(engine: Engine) -> bool:
    with engine.connect() as connection:
        revisions = connection.execute(text("SELECT version_num FROM alembic_version")).scalars()
        if set(revisions) != {SCHEMA_REVISION}:
            return False
        # Verify the foundation schema exists without returning business values.
        connection.execute(
            text(
                "SELECT id, name, timezone, demo_mode, created_at, updated_at "
                "FROM organizations LIMIT 0"
            )
        )
        return True
