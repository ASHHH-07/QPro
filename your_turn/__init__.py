"""Application factory for the local Your Turn reception queue."""

import os
import secrets
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path

from flask import Flask

from . import db, routes


def local_secret(directory, name):
    path = directory / name
    if not path.exists():
        with path.open("x", encoding="ascii") as file:
            file.write(secrets.token_urlsafe(32))
    value = path.read_text(encoding="ascii").strip()
    if not value:
        raise RuntimeError(f"Empty local credential file: {path}")
    return value


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    instance = Path(app.instance_path)
    app.config.from_mapping(
        DATABASE=instance / "queue.sqlite3",
        SECRET_KEY=os.environ.get("YOUR_TURN_SECRET_KEY"),
        STAFF_PASSWORD=os.environ.get("YOUR_TURN_STAFF_PASSWORD"),
        TICKET_LIFETIME=24 * 60 * 60,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_NAME="your_turn_session",
        MAX_CONTENT_LENGTH=8192,
        TRUSTED_HOSTS=["localhost", "127.0.0.1", "[::1]"],
        DEMO_HOST=os.environ.get("YOUR_TURN_DEMO_HOST"),
    )
    if test_config:
        app.config.update(test_config)

    # A QR code scanned on another device needs the demo computer's address.
    # Keep loopback as the default and never accept arbitrary Host headers.
    if app.config["DEMO_HOST"]:
        address = IPv4Address(app.config["DEMO_HOST"])
        networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
        if not any(address in IPv4Network(network) for network in networks):
            raise ValueError("YOUR_TURN_DEMO_HOST must be a private LAN IPv4 address")
        app.config["TRUSTED_HOSTS"].append(str(address))

    instance.mkdir(mode=0o700, exist_ok=True)
    if not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"] = local_secret(instance, "secret-key")
    if not app.config["STAFF_PASSWORD"]:
        app.config["STAFF_PASSWORD"] = local_secret(instance, "staff-password.txt")

    app.teardown_appcontext(db.close_db)
    app.cli.add_command(db.init_db)
    app.register_blueprint(routes.bp)
    return app
