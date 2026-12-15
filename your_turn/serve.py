"""Run the organization workspaces behind a local HTTPS reverse proxy."""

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


def run(app, **listener):
    stop = Event()
    sender = Thread(target=run_sender, args=(app, stop), daemon=True)
    sender.start()
    origin = app.config["PUBLIC_ORIGIN"]
    print(f"Sign in at {origin}/login and open Room display from the desk.", flush=True)
    try:
        # Only the loopback proxy supplies client addresses and the original scheme.
        serve(
            app,
            **listener,
            trusted_proxy="127.0.0.1",
            trusted_proxy_count=1,
            trusted_proxy_headers={"x-forwarded-for", "x-forwarded-proto"},
            max_request_body_size=524288,
        )
    finally:
        stop.set()
        sender.join(timeout=6)


def main():
    origin = os.environ.get("YOUR_TURN_PUBLIC_ORIGIN")
    if not origin:
        raise SystemExit("Set YOUR_TURN_PUBLIC_ORIGIN to the HTTPS address of the proxy.")
    directory = os.environ.get("YOUR_TURN_DATA_DIR") or Path("instance") / "hosted"
    app = hosted_app(origin, directory)
    run(app, host="127.0.0.1", port=int(os.environ.get("YOUR_TURN_PORT", "8080")))


if __name__ == "__main__":
    main()
