"""Bring the local demo database up to the code: start PostgreSQL, migrate, load synthetic data.

Run from the project root (or with the PyCharm Run button):

    python scripts/update_local.py            # migrate + explicit seeds + verify
    python scripts/update_local.py --install  # first install the pinned Python packages too

Each step is an explicit, documented command (README, "PostgreSQL and synthetic data"); this
script only runs them in order and stops at the first failure. It never resets data, never
downgrades and never connects to a remote database: the settings refuse non-local URLs. The
seeds keep user edits and passwords. Output is mirrored to the ignored .local/update_local.log;
no credential is printed.
"""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
ALEMBIC = [PY, "-m", "alembic", "-c", "backend/alembic.ini"]


def steps(install: bool) -> list[tuple[str, list[str], bool]]:
    """(name, command, stop on failure)."""
    plan = [
        ("postgres", [PY, "scripts/local_postgres.py", "start"], True),
        ("migrate", [*ALEMBIC, "upgrade", "head"], True),
        ("revision", [*ALEMBIC, "current"], False),
        ("demo accounts", [PY, "-m", "app.seed_demo_clean"], False),
        ("scenario pack", [PY, "-m", "app.seed_scenarios", "--apply"], False),
        ("verify", [PY, "-m", "app.seed_scenarios", "--verify"], False),
    ]
    if install:
        plan.insert(0, ("python packages", [PY, "-m", "pip", "install", "-q", "-r",
                                            "backend/requirements.lock"], True))  # fmt: skip
    return plan


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--install", action="store_true", help="install the pinned packages first")
    args = parser.parse_args()
    (ROOT / ".local").mkdir(exist_ok=True)
    failed: list[str] = []
    with (ROOT / ".local" / "update_local.log").open("w", encoding="utf-8") as log:
        for name, command, critical in steps(args.install):
            run = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            text = f"=== {name}\n{(run.stdout + run.stderr).strip()}\n[exit {run.returncode}]\n"
            print(text, flush=True)
            log.write(text)
            if run.returncode:
                failed.append(name)
                if critical:
                    break
        result = f"FAILED: {', '.join(failed)}" if failed else "DONE"
        print(f"=== {result}")
        log.write(f"=== {result}\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
