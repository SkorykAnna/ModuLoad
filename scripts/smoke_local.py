"""Start local services, verify HTTP/proxy health, then stop only those processes.

This deliberately disables database configuration to verify the unavailable-DB path.
It does not verify browser rendering or a PostgreSQL migration.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]


def require_free_port(port: int) -> None:
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            raise SystemExit(
                f"Port {port} is occupied; existing processes were left untouched."
            ) from None


def request(path: str, port: int) -> tuple[int, bytes]:
    opener = build_opener(ProxyHandler({}))  # Never send local probes through an external proxy.
    try:
        with opener.open(f"http://127.0.0.1:{port}{path}", timeout=2) as response:
            return response.status, response.read()
    except HTTPError as error:
        return error.code, error.read()


def wait_until_running(process: subprocess.Popen[bytes], port: int, path: str) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Local service on port {port} exited before startup")
        try:
            status, _ = request(path, port)
            if status == 200:
                return
        except (URLError, TimeoutError, ConnectionError):
            pass
        time.sleep(0.2)
    raise RuntimeError(f"Local service on port {port} did not start within 30 seconds")


def main() -> None:
    node = shutil.which("node")
    vite = ROOT / "frontend/node_modules/vite/bin/vite.js"
    if node is None or not vite.is_file():
        raise SystemExit("Install frontend dependencies before running this smoke check")
    for port in (8000, 5173):
        require_free_port(port)
    environment = os.environ | {"TMS_DATABASE_URL": "", "TMS_DEMO_MODE": "true"}
    processes: list[subprocess.Popen[bytes]] = []
    with tempfile.TemporaryFile() as output:
        try:
            for command, directory in (
                (
                    [
                        sys.executable,
                        "-m",
                        "uvicorn",
                        "app.main:app",
                        "--app-dir",
                        "backend",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        "8000",
                    ],
                    ROOT,
                ),
                ([node, str(vite), "--host", "127.0.0.1"], ROOT / "frontend"),
            ):
                processes.append(
                    subprocess.Popen(
                        command,
                        cwd=directory,
                        env=environment,
                        stdout=output,
                        stderr=subprocess.STDOUT,
                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                    )
                )
            wait_until_running(processes[0], 8000, "/api/v1/health/live")
            wait_until_running(processes[1], 5173, "/")
            for port in (8000, 5173):
                status, body = request("/api/v1/health/live", port)
                assert status == 200 and json.loads(body)["status"] == "alive"
                status, body = request("/api/v1/health/ready", port)
                assert status == 503 and json.loads(body)["code"] == "DATABASE_NOT_READY"
            status, body = request("/", 5173)
            assert status == 200 and b"/src/main.tsx" in body
            print("PASS: backend live=200, unconfigured DB ready=503; frontend HTTP and API proxy.")
            print("PostgreSQL and browser rendering were not verified by this check.")
        finally:
            for process in reversed(processes):
                if process.poll() is None:
                    if os.name == "nt":
                        # The Windows venv launcher may own a child Python process.
                        # Stop only this Popen-owned tree, including bundler helpers.
                        subprocess.run(
                            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW,
                            check=False,
                        )
                    else:
                        process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)


if __name__ == "__main__":
    main()
