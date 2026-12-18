import os

from alembic import context
from sqlalchemy import create_engine, pool

from app.config import Settings
from app.db import (  # noqa: F401 — register metadata
    approval_models,
    directory_models,
    document_models,
    execution_models,
    inventory_models,
    operation_models,
    plan_models,
    reference_models,
    scenario_models,
    shipment_models,
    tracking_models,
    trip_models,
)
from app.db.models import Base

# Downgrades of the older revisions drop tables and columns with their data. They are refused
# unless this variable names a throwaway database; the refusal rolls the whole run back.
DOWNGRADE_FLAG = "TMS_ALLOW_DOWNGRADE"
DISPOSABLE = "disposable-database"


def refuse_downgrade(ctx, step, heads, run_args) -> None:  # noqa: ANN001 — alembic callback
    if not step.is_upgrade and os.environ.get(DOWNGRADE_FLAG) != DISPOSABLE:
        raise RuntimeError(
            "Downgrades are refused: they can drop data. Only for a throwaway database set "
            f"{DOWNGRADE_FLAG}={DISPOSABLE}; never on a database with data you keep."
        )


supplied_connection = context.config.attributes.get("connection")
database_url = None
if supplied_connection is None:
    settings = Settings()
    if settings.database_url is None:
        raise RuntimeError("Configure the local demo database in .env before running migrations")
    database_url = settings.database_url.get_secret_value()

if context.is_offline_mode():
    context.configure(
        url=database_url,
        target_metadata=Base.metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        on_version_apply=refuse_downgrade,
    )
    with context.begin_transaction():
        context.run_migrations()
elif supplied_connection is not None:
    context.configure(
        connection=supplied_connection,
        target_metadata=Base.metadata,
        compare_type=True,
        on_version_apply=refuse_downgrade,
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(
        database_url,
        poolclass=pool.NullPool,
        hide_parameters=True,
        connect_args={"connect_timeout": 3},
    )
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=Base.metadata,
                compare_type=True,
                on_version_apply=refuse_downgrade,
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()
