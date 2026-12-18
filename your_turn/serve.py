"""Run the organization workspaces behind Caddy or Railway’s HTTPS edge."""

import os
import sqlite3
from pathlib import Path
from threading import Event, Thread

from waitress import serve

from . import create_app, db, maintenance, push


def hosted_app(origin, directory):
    app = create_app(data_dir=directory, public_origin=origin)
    with app.app_context():
        db.ensure_schema()
    return app


def run_sender(app, stop):
    with app.app_context():
        push.process_alerts(stop)


def run(app, *, trusted_proxy="127.0.0.1", **listener):
    stop = Event()
    sender = Thread(target=run_sender, args=(app, stop), daemon=True)
    sender.start()
    origin = app.config["PUBLIC_ORIGIN"]
    print(f"Sign in at {origin}/login and open Room display from the desk.", flush=True)
    try:
        # Never trust forwarded Host. Railway must be reached only through its edge.
        serve(
            app,
            **listener,
            trusted_proxy=trusted_proxy,
            trusted_proxy_count=1,
            trusted_proxy_headers=(
                {"x-forwarded-proto"}
                if trusted_proxy == "*"
                else {"x-forwarded-for", "x-forwarded-proto"}
            ),
            max_request_body_size=524288,
        )
    finally:
        stop.set()
        sender.join(timeout=6)


def railway_service():
    mount = Path(os.environ.get("RAILWAY_VOLUME_MOUNT_PATH", ""))
    if not mount.is_absolute() or not mount.is_dir():
        raise SystemExit("Attach a persistent Railway volume before starting QPro.")
    directory = Path(os.environ.get("YOUR_TURN_DATA_DIR") or mount).resolve()
    if not directory.is_relative_to(mount.resolve()):
        raise SystemExit("YOUR_TURN_DATA_DIR must be on the Railway volume.")
    domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN")
    origin = os.environ.get("YOUR_TURN_PUBLIC_ORIGIN")
    if not origin and not domain:
        raise SystemExit("Generate a Railway public domain before starting QPro.")
    origin = origin or f"https://{domain}"
    if origin.split("://")[-1].split(":")[0] == "healthcheck.railway.app":
        raise SystemExit("The readiness probe cannot be the public domain.")
    app = hosted_app(origin, directory)
    app.config["HEALTHCHECK_HOST"] = "healthcheck.railway.app"
    app.config["TRUSTED_HOSTS"].append(app.config["HEALTHCHECK_HOST"])

    @app.get("/healthz")
    def readiness():
        try:
            maintenance.check_storage()
        except (OSError, sqlite3.Error, RuntimeError):
            return "Unavailable", 503
        return "OK"

    return app


def main():
    if os.environ.get("RAILWAY_SERVICE_ID"):
        port = os.environ.get("PORT", "")
        if (
            not port.isascii()
            or not port.isdecimal()
            or len(port) > 5
            or not 1 <= int(port) <= 65535
        ):
            raise SystemExit("Set PORT to a valid listener port.")
        run(railway_service(), host="0.0.0.0", port=int(port), trusted_proxy="*")
        return
    origin = os.environ.get("YOUR_TURN_PUBLIC_ORIGIN")
    if not origin:
        raise SystemExit("Set YOUR_TURN_PUBLIC_ORIGIN to the HTTPS address of the proxy.")
    directory = os.environ.get("YOUR_TURN_DATA_DIR") or Path("instance") / "hosted"
    app = hosted_app(origin, directory)
    run(app, host="127.0.0.1", port=int(os.environ.get("YOUR_TURN_PORT", "8080")))


if __name__ == "__main__":
    main()
