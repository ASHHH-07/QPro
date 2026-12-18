"""Application factory for the QPro reception queue."""

import os
import re
import secrets
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path

from flask import Flask, abort, request

from . import accounts, db, directory, push, routes


def local_secret(directory, name):
    path = directory / name
    if not path.exists():
        with open(
            path, "x", encoding="ascii", opener=lambda p, flags: os.open(p, flags, 0o600)
        ) as file:
            file.write(secrets.token_urlsafe(32))
    value = path.read_text(encoding="ascii").strip()
    if not value:
        raise RuntimeError(f"Empty local credential file: {path}")
    return value


def configure_origin(app, origin):
    # One exact public origin, including any non-default port. Never derive
    # private links from a forwarded host supplied by a visitor.
    if not re.fullmatch(
        r"https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*"
        r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?::[1-9][0-9]{0,4})?",
        origin,
    ):
        raise ValueError("Set a lowercase HTTPS origin without a path or trailing slash.")
    authority = origin.removeprefix("https://")
    hostname, _, port = authority.partition(":")
    if port and (int(port) > 65535 or port == "443"):
        raise ValueError("Invalid port. Omit the default HTTPS port.")
    app.config.update(
        PUBLIC_ORIGIN=origin,
        TRUSTED_HOSTS=[hostname],
        SESSION_COOKIE_NAME="__Host-your_turn_session",
        SESSION_COOKIE_SECURE=True,
    )

    @app.before_request
    def require_public_origin():
        if (
            request.host == app.config.get("HEALTHCHECK_HOST")
            and request.endpoint == "readiness"
            and request.method in {"GET", "HEAD"}
        ):
            return
        if not request.is_secure or request.host != authority:
            abort(400, "Use the configured HTTPS address.")


def create_app(test_config=None, *, data_dir=None, public_origin=None):
    app = Flask(
        __name__,
        instance_relative_config=True,
        instance_path=str(Path(data_dir).resolve()) if data_dir else None,
    )
    instance = Path(app.instance_path)
    app.config.from_mapping(
        LANGUAGES={
            "en": "English",
            "hi": "हिन्दी",
            "ml": "മലയാളം",
            "ta": "தமிழ்",
            "kn": "ಕನ್ನಡ",
            "te": "తెలుగు",
            "mr": "मराठी",
            "bn": "বাংলা",
            "fr": "Français",
            "de": "Deutsch",
            "es": "Español",
            "pt": "Português",
            "it": "Italiano",
            "ar": "العربية",
        },
        DATABASE=instance / "queue.sqlite3",
        SECRET_KEY=os.environ.get("YOUR_TURN_SECRET_KEY"),
        STAFF_PASSWORD=os.environ.get("YOUR_TURN_STAFF_PASSWORD"),
        SUPER_ADMIN_PASSWORD=os.environ.get("YOUR_TURN_SUPER_ADMIN_PASSWORD"),
        LOCAL_ADMIN_PASSWORD=os.environ.get("YOUR_TURN_LOCAL_ADMIN_PASSWORD"),
        TICKET_LIFETIME=24 * 60 * 60,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_NAME="your_turn_session",
        MAX_CONTENT_LENGTH=8192,
        TRUSTED_HOSTS=["localhost", "127.0.0.1", "[::1]"],
        DEMO_HOST=os.environ.get("YOUR_TURN_DEMO_HOST"),
        VAPID_KEY_FILE=os.environ.get("YOUR_TURN_VAPID_KEY_FILE"),
        VAPID_SUBJECT=os.environ.get("YOUR_TURN_VAPID_SUBJECT", "mailto:demo@example.com"),
    )
    if test_config:
        app.config.update(test_config)

    # A QR code scanned on another device needs the demo computer's address.
    # Keep loopback as the default and never accept arbitrary Host headers.
    if public_origin is not None:
        configure_origin(app, public_origin)
    elif app.config["DEMO_HOST"]:
        address = IPv4Address(app.config["DEMO_HOST"])
        networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
        if not any(address in IPv4Network(network) for network in networks):
            raise ValueError("YOUR_TURN_DEMO_HOST must be a private LAN IPv4 address")
        app.config["TRUSTED_HOSTS"].append(str(address))

    instance.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"] = local_secret(instance, "secret-key")
    if not app.config["STAFF_PASSWORD"]:
        app.config["STAFF_PASSWORD"] = local_secret(instance, "staff-password.txt")

    app.teardown_appcontext(db.close_db)
    app.teardown_appcontext(directory.close_directory)
    push.configure(app)
    app.cli.add_command(db.init_db)
    app.cli.add_command(push.send_alerts)
    app.register_blueprint(routes.bp)
    app.register_blueprint(accounts.bp)
    from . import security

    app.register_blueprint(security.bp)
    from . import (
        reports,  # noqa: F401
        workspace,
    )

    app.register_blueprint(workspace.bp)
    from . import business

    app.register_blueprint(business.bp)
    from . import maintenance

    app.cli.add_command(maintenance.backup)
    app.cli.add_command(maintenance.restore_command)
    return app
