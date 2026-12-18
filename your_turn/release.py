"""Run the release checks. With --start, update a provisioned single-host instance."""

import argparse
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def verify():
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("YOUR_TURN_", "QPRO_"))}
    for args in (["pip", "check"], ["unittest", "discover", "-q"]):
        subprocess.run([sys.executable, "-B", "-m", *args], env=clean, check=True)


def start():
    from . import create_app, maintenance, serve
    from .db import ensure_schema

    if os.environ.get("RAILWAY_SERVICE_ID"):
        raise SystemExit("Use python -m your_turn.serve with a persistent Railway volume.")
    origin = os.environ.get("YOUR_TURN_PUBLIC_ORIGIN")
    data = os.environ.get("YOUR_TURN_DATA_DIR")
    if not origin or not data or not Path(data).is_absolute():
        raise SystemExit("Supply the public HTTPS origin and an absolute private data directory.")
    if len(os.getenv("QPRO_BACKUP_PASSPHRASE", "")) < 20:
        raise SystemExit("Set a separate backup passphrase of at least 20 characters.")
    path = Path(data)
    if (
        path.joinpath("queue.sqlite3").exists()
        and not path.joinpath("queue.directory.sqlite3").exists()
    ):
        raise SystemExit(
            "Make a private offline backup and complete the initial workspace upgrade first."
        )
    app = create_app(data_dir=path, public_origin=origin)
    backup_folder = Path(os.getenv("QPRO_BACKUP_DIR") or path / "backups")
    with app.app_context():
        if (path / "queue.directory.sqlite3").is_file():
            destination = backup_folder / datetime.now(timezone.utc).strftime(
                "pre-release-%Y%m%d-%H%M%S-%f.qpro"
            )
            maintenance.snapshot(destination)
        ensure_schema()
        maintenance.maintain()
    serve.run(app, host="127.0.0.1", port=int(os.getenv("YOUR_TURN_PORT", "8080")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--start", action="store_true", help="Back up, migrate and serve the configured instance"
    )
    args = parser.parse_args()
    verify()
    if args.start:
        start()
