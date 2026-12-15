"""Explicit local PostgreSQL setup/start/stop. Never resets or imports source data."""

from __future__ import annotations

import argparse
import hashlib
import os
import secrets
import socket
import subprocess
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local/postgres"
DATA = LOCAL / "data"
BIN = LOCAL / "pgsql/bin"
VERSION = "17.12-4"
ARCHIVE = f"postgresql-{VERSION}-windows-x64-binaries.zip"
URL = f"https://get.enterprisedb.com/postgresql/{ARCHIVE}"
SHA256 = "a8cc32b7b87f849fe02f53a07a08f5f3fea1941bd607d347f1454e0502806a08"


def digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def download() -> None:
    LOCAL.mkdir(parents=True, exist_ok=True)
    archive = LOCAL / ARCHIVE
    if not archive.exists():
        temporary = archive.with_suffix(".partial")
        urllib.request.urlretrieve(URL, temporary)
        if digest(temporary) != SHA256:
            raise SystemExit("Archive checksum mismatch; nothing extracted or executed")
        temporary.replace(archive)
    if digest(archive) != SHA256:
        raise SystemExit("Archive checksum mismatch; nothing extracted or executed")
    if not (BIN / "postgres.exe").exists():
        with zipfile.ZipFile(archive) as bundle:
            for member in bundle.infolist():
                if member.filename.startswith(("pgsql/bin/", "pgsql/lib/", "pgsql/share/")):
                    target = (LOCAL / member.filename).resolve()
                    if not target.is_relative_to(LOCAL.resolve()):
                        raise SystemExit("Unsafe archive path")
                    bundle.extract(member, LOCAL)
    print("Verified official PostgreSQL archive and extracted local runtime.")


def run(*arguments: str, allow_failure: bool = False) -> int:
    command = [str(BIN / arguments[0]), *arguments[1:]]
    with (LOCAL / "bootstrap.log").open("ab") as log:
        # A Windows postgres child can inherit pipe handles even after pg_ctl exits.
        # A real log file avoids waiting forever for pipe EOF during startup.
        result = subprocess.run(
            command,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    if result.returncode and not allow_failure:
        raise SystemExit(f"{arguments[0]} failed; inspect ignored .local/postgres/bootstrap.log")
    return result.returncode


def start() -> None:
    if not (DATA / "PG_VERSION").exists():
        raise SystemExit("Run init first; no existing database was modified")
    if run("pg_ctl.exe", "status", "-D", str(DATA), allow_failure=True) == 0:
        print("This project's PostgreSQL is already running.")
        return
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", 55432))
        except OSError:
            raise SystemExit("Port 55432 occupied; existing service left untouched") from None
    run(
        "pg_ctl.exe",
        "start",
        "-D",
        str(DATA),
        "-l",
        str(LOCAL / "server.log"),
        "-o",
        "-h 127.0.0.1 -p 55432",
        "-w",
        "-t",
        "60",
    )
    print("Local PostgreSQL running at 127.0.0.1:55432.")


def initialize() -> None:
    if not (BIN / "initdb.exe").exists():
        raise SystemExit("Run download first")
    password_file = LOCAL / "admin.password"
    if not (DATA / "PG_VERSION").exists():
        if DATA.exists() and any(DATA.iterdir()):
            raise SystemExit("Nonempty unrecognized data directory; refusing to overwrite")
        if not password_file.exists():
            with password_file.open("x", encoding="utf-8") as target:
                target.write(secrets.token_urlsafe(32))
        run(
            "initdb.exe",
            "-D",
            str(DATA),
            "-U",
            "cubature_admin",
            "--pwfile",
            str(password_file),
            "--auth-local=scram-sha-256",
            "--auth-host=scram-sha-256",
            "--encoding=UTF8",
            "--no-locale",
        )
    start()
    # Imports remain lazy: downloading the database does not require app configuration.
    import psycopg
    from app.config import Settings
    from psycopg import sql
    from setup_local import create_local_env
    from sqlalchemy.engine import make_url

    if not (ROOT / ".env").exists():
        create_local_env(ROOT / ".env")
    settings = Settings()
    if settings.database_url is None:
        raise SystemExit("Configure the local database URL; existing .env left unchanged")
    url = make_url(settings.database_url.get_secret_value())
    if url.host != "127.0.0.1" or url.port != 55432:
        raise SystemExit("Existing .env targets a different endpoint; left unchanged")
    with psycopg.connect(
        host="127.0.0.1",
        port=55432,
        dbname="postgres",
        user="cubature_admin",
        password=password_file.read_text(),
        autocommit=True,
    ) as connection:
        # Never write credential-bearing role statements to PostgreSQL error logs.
        connection.execute("SET log_statement = 'none'")
        connection.execute("SET log_min_error_statement = 'panic'")
        if not connection.execute("SELECT 1 FROM pg_roles WHERE rolname='tms_demo'").fetchone():
            connection.execute(
                sql.SQL(
                    "CREATE ROLE tms_demo LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE"
                ).format(sql.Literal(url.password))
            )
        if not connection.execute("SELECT 1 FROM pg_database WHERE datname='tms_demo'").fetchone():
            connection.execute("CREATE DATABASE tms_demo OWNER tms_demo")
    print(
        "Demo database and non-superuser app role prepared. "
        "No migrations or seed run automatically."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["download", "init", "start", "stop", "status"])
    action = parser.parse_args().action
    if action == "download":
        download()
    elif action == "init":
        initialize()
    elif action == "start":
        start()
    elif action == "stop":
        run("pg_ctl.exe", "stop", "-D", str(DATA), "-m", "fast", "-w")
        print("Local PostgreSQL stopped; data retained.")
    else:
        print(
            "Running"
            if run("pg_ctl.exe", "status", "-D", str(DATA), allow_failure=True) == 0
            else "Not running"
        )


if __name__ == "__main__":
    main()
