"""Opt-in real PostgreSQL gate. Uses a fresh schema inside a rolled-back transaction."""

import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from pydantic import SecretStr
from sqlalchemy import create_engine, insert, inspect, text
from sqlalchemy.exc import IntegrityError

from app.config import Settings
from app.db.models import Base, Organization


@pytest.mark.postgres
def test_fresh_migration_constraints_and_metadata():
    url = os.environ.get("TMS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("TMS_TEST_DATABASE_URL not set; real PostgreSQL gate NOT verified")
    Settings(_env_file=None, database_url=SecretStr(url), demo_mode=True)
    engine = create_engine(url, connect_args={"connect_timeout": 3})
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                schema = f"test_{uuid4().hex}"
                connection.execute(text(f'CREATE SCHEMA "{schema}"'))
                connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
                config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
                command.upgrade(config, "head")  # A repeat upgrade must be a no-op.
                assert set(inspect(connection).get_table_names()) == {
                    *Base.metadata.tables,
                    "alembic_version",
                }
                assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
                connection.execute(
                    insert(Organization).values(
                        id=uuid4(),
                        name="Synthetic Test Organization",
                        timezone="America/Chicago",
                    )
                )
                for changes in ({"name": " "}, {"demo_mode": False}, {"timezone": " "}):
                    with pytest.raises(IntegrityError), connection.begin_nested():
                        values = {"id": uuid4(), "name": "Synthetic", "timezone": "America/Chicago"}
                        connection.execute(insert(Organization).values(values | changes))
            finally:
                transaction.rollback()  # No persistent test schema/data, no database reset.
    finally:
        engine.dispose()
