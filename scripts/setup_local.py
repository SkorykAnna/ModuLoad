"""Generate local-only DB credentials without printing them or overwriting .env."""

import secrets
from pathlib import Path


def create_local_env(destination: Path) -> None:
    password = secrets.token_urlsafe(32)
    try:
        with destination.open("x", encoding="utf-8") as output:
            output.write(
                "# Generated local demo credentials; never commit.\n"
                "TMS_DEMO_MODE=true\n"
                f"TMS_DB_PASSWORD={password}\n"
                f"TMS_DATABASE_URL=postgresql+psycopg://tms_demo:{password}"
                "@127.0.0.1:55432/tms_demo\n"
            )
    except FileExistsError:
        raise SystemExit(".env already exists; left unchanged. Review it locally.") from None
    print("Created ignored .env with generated credentials. No database was started or modified.")


def main() -> None:
    create_local_env(Path(__file__).resolve().parents[1] / ".env")


if __name__ == "__main__":
    main()
