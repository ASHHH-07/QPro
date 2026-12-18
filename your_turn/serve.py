"""Run one persistent reception queue behind Caddy or Railway's HTTPS edge."""

import os
from pathlib import Path
from threading import Event, Thread

from waitress import serve

from . import create_app, db, push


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
    print(f"Desk at {origin}/staff | Room display at {origin}/board", flush=True)
    try:
        # Use only the scheme from the proxy. Never allow proxy headers to
        # override the Host used for private ticket links or session checks.
        serve(
            app,
            **listener,
            trusted_proxy=trusted_proxy,
            trusted_proxy_headers={"x-forwarded-proto"},
            max_request_body_size=8192,
        )
    finally:
        stop.set()
        sender.join(timeout=6)


def railway_service():
    mount = os.environ.get("RAILWAY_VOLUME_MOUNT_PATH")
    if not mount or not Path(mount).is_dir():
        raise SystemExit("Attach a persistent Railway volume before starting QPro.")
    directory = Path(os.environ.get("YOUR_TURN_DATA_DIR") or mount).resolve()
    if not directory.is_relative_to(Path(mount).resolve()):
        raise SystemExit("YOUR_TURN_DATA_DIR must be on the Railway volume.")
    domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN")
    origin = os.environ.get("YOUR_TURN_PUBLIC_ORIGIN")
    if not origin and not domain:
        raise SystemExit("Generate a Railway public domain before starting QPro.")
    app = hosted_app(origin or f"https://{domain}", directory)
    # Railway health probes have a separate Host and do not use the public
    # origin. Only the readiness endpoint can answer on this hostname.
    app.config["HEALTHCHECK_HOST"] = "healthcheck.railway.app"
    app.config["TRUSTED_HOSTS"].append(app.config["HEALTHCHECK_HOST"])

    @app.get("/healthz")
    def readiness():
        if not db.get_db().execute("SELECT run FROM queue_state").fetchone():
            return "Unavailable", 503
        return "OK"

    return app


def main():
    if os.environ.get("RAILWAY_SERVICE_ID"):
        # The Railway edge terminates TLS and supplies X-Forwarded-Proto.
        run(railway_service(), host="0.0.0.0", port=int(os.environ["PORT"]), trusted_proxy="*")
        return
    origin = os.environ.get("YOUR_TURN_PUBLIC_ORIGIN")
    if not origin:
        raise SystemExit("Set YOUR_TURN_PUBLIC_ORIGIN to the HTTPS address of the proxy.")
    directory = os.environ.get("YOUR_TURN_DATA_DIR") or Path("instance") / "hosted"
    app = hosted_app(origin, directory)
    run(app, host="127.0.0.1", port=int(os.environ.get("YOUR_TURN_PORT", "8080")))


if __name__ == "__main__":
    main()
