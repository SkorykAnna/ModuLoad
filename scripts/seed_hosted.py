"""Load the synthetic resource-demo-v1 pack into the hosted test database (owner only).

    python scripts/seed_hosted.py

This changes a remote database: run it only when the owner decides to. It asks for the Supabase
connection string without echoing it, keeps it in memory only (never on disk, in the log or on
the console) and runs: dry run → apply → verify. The seed only adds missing synthetic records,
fills synthetic fields that are still unknown and keeps edits. It never migrates; apply migrations first (README, "Hosted test stand").
"""

import getpass
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    raw = getpass.getpass("Supabase connection string (hidden, not saved): ").strip()
    if not raw:
        print("Cancelled: nothing was changed.")
        return 1
    url = re.sub(r"^postgres(ql)?(\+psycopg)?://", "postgresql+psycopg://", raw).split("?")[0]
    url += "?sslmode=require"
    env = {**os.environ, "TMS_DEPLOYMENT": "hosted", "TMS_DATABASE_URL": url}
    steps = [
        ("dry run", ["-m", "app.seed_scenarios"]),
        ("apply", ["-m", "app.seed_scenarios", "--apply", "--allow-hosted"]),
        ("verify", ["-m", "app.seed_scenarios", "--verify"]),
    ]
    (ROOT / ".local").mkdir(exist_ok=True)
    with (ROOT / ".local" / "seed_hosted.log").open("w", encoding="utf-8") as log:
        for name, args in steps:
            run = subprocess.run(
                [sys.executable, *args], cwd=ROOT, env=env, capture_output=True, text=True
            )
            out = (run.stdout + run.stderr).replace(url, "<connection string>").strip()
            text = f"=== {name}\n{out[-3000:]}\n[exit {run.returncode}]\n"
            print(text, flush=True)
            log.write(text)
            if run.returncode:
                print("=== FAILED, see above")
                return 1
        log.write("=== DONE\n")
    print("=== DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
