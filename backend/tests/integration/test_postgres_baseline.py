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


TABLES_SQL = text(
    "SELECT c.relname, c.relrowsecurity FROM pg_class c "
    "JOIN pg_namespace n ON n.oid = c.relnamespace "
    "WHERE n.nspname = current_schema() AND c.relkind IN ('r', 'p') ORDER BY 1"
)


@pytest.mark.postgres
def test_every_table_has_row_level_security_and_no_api_grants():
    """ADR 0007 on a fresh chain and on an upgrade from 0021, checked in the catalog."""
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
                # An existing database at 0021 has the gap this revision closes.
                command.upgrade(config, "0021_user_profile")
                before = dict(connection.execute(TABLES_SQL).tuples().all())
                open_tables = {name for name, protected in before.items() if not protected}
                assert {"contact_methods", "driver_credentials"} <= open_tables
                command.upgrade(config, "head")
                command.upgrade(config, "head")  # repeat is a no-op
                after = dict(connection.execute(TABLES_SQL).tuples().all())
                assert set(after) == {*Base.metadata.tables, "alembic_version"}
                assert [name for name, protected in after.items() if not protected] == []
                api_roles = connection.scalars(
                    text("SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')")
                ).all()
                for role in api_roles:  # only where the Supabase roles exist
                    granted = connection.scalars(
                        text(
                            "SELECT c.relname FROM pg_class c "
                            "JOIN pg_namespace n ON n.oid = c.relnamespace "
                            "WHERE n.nspname = current_schema() AND c.relkind IN ('r', 'p') AND "
                            "has_table_privilege(:role, c.oid, "
                            "'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')"
                        ),
                        {"role": role},
                    ).all()
                    assert granted == [], f"{role} keeps privileges on {granted}"
                # RLS without policies hides every row from a role that is not the owner.
                can_create_role = connection.scalar(
                    text(
                        "SELECT rolsuper OR rolcreaterole FROM pg_roles "
                        "WHERE rolname = current_user"
                    )
                )
                if can_create_role:
                    probe = f"tms_rls_probe_{uuid4().hex[:12]}"
                    connection.execute(text(f'CREATE ROLE "{probe}" NOLOGIN'))
                    connection.execute(text(f'GRANT USAGE ON SCHEMA "{schema}" TO "{probe}"'))
                    connection.execute(text(f'GRANT SELECT ON organizations TO "{probe}"'))
                    connection.execute(
                        insert(Organization).values(
                            id=uuid4(), name="Synthetic RLS Org", timezone="America/Chicago"
                        )
                    )
                    connection.execute(text(f'SET LOCAL ROLE "{probe}"'))
                    assert connection.scalar(text("SELECT count(*) FROM organizations")) == 0
                    connection.execute(text("RESET ROLE"))
                    # The owner (the backend role) still reads and writes normally.
                    assert connection.scalar(text("SELECT count(*) FROM organizations")) >= 1
            finally:
                transaction.rollback()  # the probe role and schema disappear with the rollback
    finally:
        engine.dispose()


@pytest.mark.postgres
def test_downgrade_is_refused_unless_the_database_is_disposable(monkeypatch):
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
                command.upgrade(config, "0021_user_profile")
                monkeypatch.delenv("TMS_ALLOW_DOWNGRADE", raising=False)
                with pytest.raises(RuntimeError, match="Downgrades are refused"):
                    with connection.begin_nested():
                        command.downgrade(config, "0020_roles")
                columns = {c["name"] for c in inspect(connection).get_columns("users")}
                assert {"full_name", "email"} <= columns  # nothing was dropped
                # The newest revisions refuse even on a throwaway database.
                command.upgrade(config, "head")
                monkeypatch.setenv("TMS_ALLOW_DOWNGRADE", "disposable-database")
                with pytest.raises(RuntimeError, match="reviewed migration"):
                    with connection.begin_nested():
                        command.downgrade(config, "0022_protect_all_tables")
            finally:
                transaction.rollback()
    finally:
        engine.dispose()
