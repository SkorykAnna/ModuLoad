import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
LOCAL_ORIGINS = frozenset({"http://127.0.0.1:5173", "http://localhost:5173"})
# Hosts Vercel assigns to the current deployment; read only in hosted mode.
VERCEL_HOST_VARIABLES = ("VERCEL_URL", "VERCEL_BRANCH_URL", "VERCEL_PROJECT_PRODUCTION_URL")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TMS_", env_file=PROJECT_ROOT / ".env", extra="ignore", hide_input_in_errors=True
    )

    demo_mode: bool = True
    # local: loopback PostgreSQL only. hosted: test deployment (Vercel + managed PostgreSQL).
    deployment: Literal["local", "hosted"] = "local"
    # Hosted mode: extra comma-separated https origins, e.g. a custom test domain.
    public_origins: str = ""
    database_url: SecretStr | None = None
    # HERE Routing API v8 key for truck road routing (ADR 0011). Server-side only.
    here_api_key: SecretStr | None = None

    @field_validator("demo_mode")
    @classmethod
    def require_demo(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Only local demo mode is implemented")
        return value

    @field_validator("database_url", "here_api_key")
    @classmethod
    def empty_database(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None or not value.get_secret_value().strip():
            return None
        return value

    @field_validator("public_origins")
    @classmethod
    def https_origins(cls, value: str) -> str:
        for origin in filter(None, (item.strip() for item in value.split(","))):
            parts = urlsplit(origin)
            if parts.scheme != "https" or not parts.hostname or parts.path not in {"", "/"}:
                raise ValueError("Public origins must be https://host values without paths")
        return value

    @model_validator(mode="after")
    def check_database_url(self) -> "Settings":
        if self.database_url is None:
            return self
        try:
            url = make_url(self.database_url.get_secret_value())
            common = (
                url.drivername == "postgresql+psycopg"
                and bool(url.username)
                and bool(url.password)
                and (url.port is None or 1 <= url.port <= 65535)
            )
            if self.deployment == "local":
                valid = (
                    common
                    and url.host in LOOPBACK_HOSTS
                    and url.database == "tms_demo"
                    and url.username == "tms_demo"
                    and not url.query
                )
            else:
                valid = (
                    common
                    and bool(url.host)
                    and url.host not in LOOPBACK_HOSTS
                    and bool(url.database)
                    and dict(url.query) == {"sslmode": "require"}
                )
        except (ArgumentError, ValueError):
            valid = False
        if not valid:
            raise ValueError(
                "Use a loopback PostgreSQL URL for tms_demo, or in hosted mode a managed "
                "PostgreSQL URL with only ?sslmode=require"
            )
        return self

    @property
    def hosted(self) -> bool:
        return self.deployment == "hosted"

    def public_hosts(self) -> set[str]:
        hosts = {
            urlsplit(origin.strip()).hostname or ""
            for origin in self.public_origins.split(",")
            if origin.strip()
        }
        hosts.update(os.environ.get(name, "") for name in VERCEL_HOST_VARIABLES)
        return {host.lower() for host in hosts if host}

    def allowed_hosts(self) -> list[str]:
        if not self.hosted:
            return ["localhost", "127.0.0.1", "[::1]"]
        # Vercel routes only this project's deployment and alias hosts to the function.
        return sorted({"*.vercel.app", *self.public_hosts()})

    def origin_allowed(self, origin: str | None, host: str | None) -> bool:
        if not origin:
            return False
        if not self.hosted:
            return origin in LOCAL_ORIGINS
        # Hosted: writes must come from the page served by this same host over https.
        return bool(host) and origin == f"https://{host}"
