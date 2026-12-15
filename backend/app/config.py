from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TMS_", env_file=PROJECT_ROOT / ".env", extra="ignore", hide_input_in_errors=True
    )

    demo_mode: bool = True
    database_url: SecretStr | None = None

    @field_validator("demo_mode")
    @classmethod
    def require_demo(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Only local demo mode is implemented")
        return value

    @field_validator("database_url")
    @classmethod
    def require_local_database(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        if not value.get_secret_value().strip():
            return None
        try:
            url = make_url(value.get_secret_value())
            valid = (
                url.drivername == "postgresql+psycopg"
                and url.host in {"127.0.0.1", "localhost", "::1"}
                and url.database == "tms_demo"
                and url.username == "tms_demo"
                and bool(url.password)
                and not url.query
                and (url.port is None or 1 <= url.port <= 65535)
            )
        except (ArgumentError, ValueError):
            valid = False
        if not valid:
            raise ValueError("Use a loopback PostgreSQL URL for tms_demo with local credentials")
        return value
