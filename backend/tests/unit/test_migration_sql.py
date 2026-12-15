from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import CheckConstraint

from app.db.models import Organization


def test_offline_postgres_baseline_matches_model_constraint_names(monkeypatch):
    """Catch naming-convention drift without pretending to test PostgreSQL execution."""
    monkeypatch.setenv(
        "TMS_DATABASE_URL",
        "postgresql+psycopg://tms_demo:offline-test@127.0.0.1:55432/tms_demo",
    )
    monkeypatch.setenv("TMS_DEMO_MODE", "true")
    output = StringIO()
    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"), output_buffer=output)
    command.upgrade(config, "head", sql=True)
    sql = output.getvalue()
    assert "CREATE TABLE organizations" in sql
    assert "TIMESTAMP WITH TIME ZONE" in sql
    for constraint in Organization.__table__.constraints:
        if isinstance(constraint, CheckConstraint):
            assert f"CONSTRAINT {constraint.name} CHECK" in sql
    assert "ck_organizations_ck_organizations_" not in sql
