from sqlalchemy import Engine, create_engine, text

from app.config import Settings

SCHEMA_REVISION = "0002_references"


def build_engine(settings: Settings) -> Engine | None:
    if settings.database_url is None:
        return None
    return create_engine(
        settings.database_url.get_secret_value(),
        connect_args={"connect_timeout": 2, "options": "-c statement_timeout=2000"},
        pool_pre_ping=True,
        pool_size=2,
        max_overflow=0,
        pool_timeout=2,
        hide_parameters=True,
    )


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
