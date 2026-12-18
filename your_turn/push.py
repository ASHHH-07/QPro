"""Ticket-scoped Web Push. Only the separate sender contacts providers."""

import base64
import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path
from threading import Event

import click
import requests
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from flask import abort, current_app, g
from flask.cli import with_appcontext
from py_vapid import Vapid
from pywebpush import WebPushException, webpush

from . import directory
from .db import QueueConflict, connect_queue, get_db, token_hash

ALERT_SECONDS = 60
# Accept only provider subscription URLs, with no alternate port or URL authority.
PROVIDER = re.compile(
    r"https://(?:fcm\.googleapis\.com/(?:fcm/send|wp)/"
    r"|updates\.push\.services\.mozilla\.com/(?:wpush/v2|push/v1)/"
    r"|web\.push\.apple\.com/)[a-zA-Z0-9_:-]+={0,2}"
)


def configure(app):
    # Use the same ticket and destination strings on the phone and the page.
    translations = {"en": {}}
    for code in app.config["LANGUAGES"]:
        if code != "en":
            with app.open_resource(f"static/locales/{code}.json") as file:
                translations[code] = json.load(file)
    app.extensions["translations"] = translations
    path = app.config["VAPID_KEY_FILE"]
    if not path:
        path = Path(app.config["DATABASE"]).with_name("vapid.pem")
    # py-vapid creates the key on first use and reopens it on subsequent runs.
    vapid = Vapid.from_file(str(path))
    raw = vapid.public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    app.config["VAPID_PUBLIC_KEY"] = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    app.extensions["vapid"] = vapid


def private_ticket(db, token, now):
    ticket = db.execute(
        "SELECT id, status, expires_at FROM tickets WHERE token_hash = ? AND expires_at > ?",
        (token_hash(token), now),
    ).fetchone()
    if ticket is None:
        abort(401, "Invalid or expired ticket link.")
    return ticket


def settings(token, device):
    db = get_db()
    now = int(time.time())
    ticket = private_ticket(db, token, now)
    language = None
    if device:
        rows = db.execute(
            """SELECT endpoint, language FROM push_subscriptions
               WHERE ticket_id = ? AND expires_at > ?""",
            (ticket["id"], now),
        )
        for row in rows:
            if hashlib.sha256(row["endpoint"].encode()).hexdigest() == device:
                language = row["language"]
                break
    return {"publicKey": current_app.config["VAPID_PUBLIC_KEY"], "language": language}


def validate_keys(keys):
    try:
        point, auth = keys["p256dh"], keys["auth"]
        if not re.fullmatch(r"[\w-]{87}", point, re.ASCII) or not re.fullmatch(
            r"[\w-]{22}", auth, re.ASCII
        ):
            raise ValueError
        raw = base64.urlsafe_b64decode(point + "=")
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
    except (KeyError, TypeError, ValueError):
        abort(400, "Invalid push keys.")
    return point, auth


def update(token, body, remove, existing_only):
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        ticket = private_ticket(db, token, now)
        if not isinstance(body, dict):
            abort(400, "Expected a subscription.")
        endpoint = body.get("endpoint")
        if (
            not isinstance(endpoint, str)
            or len(endpoint) > 2048
            or not PROVIDER.fullmatch(endpoint)
        ):
            abort(400, "Unsupported push provider.")
        if remove:
            db.execute(
                "DELETE FROM push_subscriptions WHERE ticket_id = ? AND endpoint = ?",
                (ticket["id"], endpoint),
            )
            return
        if ticket["status"] != "waiting":
            raise QueueConflict("Only waiting tickets can enable alerts.")
        language = body.get("language")
        if not isinstance(language, str) or language not in current_app.config["LANGUAGES"]:
            abort(400, "Unsupported alert language.")
        if existing_only:
            changed = db.execute(
                """UPDATE push_subscriptions SET language = ?
                   WHERE ticket_id = ? AND endpoint = ? AND expires_at > ?""",
                (language, ticket["id"], endpoint, now),
            )
            if not changed.rowcount:
                abort(412, "Alerts are no longer active.")
            return
        point, auth = validate_keys(body.get("keys"))
        expires = ticket["expires_at"]
        expiry_ms = body.get("expirationTime")
        if expiry_ms is not None:
            if type(expiry_ms) is not int or expiry_ms // 1000 <= now:
                abort(400, "Invalid subscription expiry.")
            expires = min(expires, expiry_ms // 1000)
        db.execute(
            """INSERT INTO push_subscriptions
               (ticket_id, endpoint, p256dh, auth, language, expires_at)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(ticket_id, endpoint) DO UPDATE SET
                 p256dh = excluded.p256dh, auth = excluded.auth,
                 language = excluded.language, expires_at = excluded.expires_at""",
            (ticket["id"], endpoint, point, auth, language, expires),
        )


def take_alert():
    # Claim once before network I/O. An interrupted sender can lose an alert,
    # but a restart or a second worker cannot replay it.
    with get_db() as db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        db.execute(
            """DELETE FROM push_subscriptions WHERE expires_at <= ? OR EXISTS
               (SELECT 1 FROM tickets WHERE id = push_subscriptions.ticket_id
                AND (expires_at <= ? OR status = 'closed'))""",
            (now, now),
        )
        db.execute(
            """DELETE FROM pending_alerts WHERE EXISTS
               (SELECT 1 FROM calls WHERE id = pending_alerts.call_id
                AND (called_at <= ? OR closed_at IS NOT NULL))""",
            (now - ALERT_SECONDS,),
        )
        alert = db.execute(
            """SELECT p.call_id, s.*, d.slot AS counter, d.name AS counter_name,
                      c.called_at, t.number, t.token_hash
               FROM pending_alerts p JOIN push_subscriptions s ON s.id = p.subscription_id
               JOIN calls c ON c.id = p.call_id AND c.ticket_id = s.ticket_id
               JOIN counters d ON d.id = c.counter_id
               JOIN tickets t ON t.id = c.ticket_id
               ORDER BY p.call_id LIMIT 1"""
        ).fetchone()
        if alert:
            db.execute(
                "DELETE FROM pending_alerts WHERE call_id = ? AND subscription_id = ?",
                (alert["call_id"], alert["id"]),
            )
    return alert


class ProviderSession(requests.Session):
    def post(self, url, **kwargs):
        if not PROVIDER.fullmatch(url):
            raise ValueError("Unsupported push provider")
        return super().post(url, allow_redirects=False, **kwargs)


def deliver(alert):
    number, counter = alert["number"], alert["counter"]
    labels = current_app.extensions["translations"][alert["language"]]
    destination = f"{labels.get('Counter', 'Counter')} {counter}"
    if alert["counter_name"]:
        destination = f"{alert['counter_name']} ({destination})"
    title = f"{labels.get('Ticket', 'Ticket')} {number}"
    body = labels.get("Go to {destination}", "Go to {destination}").format(destination=destination)
    # Match the original tab without putting a usable ticket key in a notification.
    ref = hashlib.sha256(alert["token_hash"]).hexdigest()[:32]
    deadline = min(alert["called_at"] + ALERT_SECONDS, alert["expires_at"])
    ttl = deadline - int(time.time())
    if ttl <= 0:
        return
    try:
        with ProviderSession() as session:
            webpush(
                subscription_info={
                    "endpoint": alert["endpoint"],
                    "keys": {"auth": alert["auth"], "p256dh": alert["p256dh"]},
                },
                data=json.dumps({"title": title, "body": body, "lang": alert["language"], "ref": ref}),
                vapid_private_key=current_app.extensions["vapid"],
                vapid_claims={"sub": current_app.config["VAPID_SUBJECT"]},
                requests_session=session,
                timeout=5,
                ttl=ttl,
                headers={"Urgency": "high"},
            )
    except WebPushException as error:
        status = getattr(error.response, "status_code", None)
        if status in (404, 410):
            with get_db() as db:
                db.execute("DELETE FROM push_subscriptions WHERE id = ?", (alert["id"],))
        else:
            current_app.logger.warning("Push provider rejected an alert.")
    except Exception:
        # Provider errors can contain private URLs, headers or response bodies.
        current_app.logger.warning("Could not send an alert.")


@click.command("send-alerts")
@with_appcontext
def send_alerts():
    """Process short-lived Web Push alerts until interrupted."""
    click.echo("Waiting for ticket alerts.")
    process_alerts(Event())


def send_round(stop):
    # One job per organization per pass. Claim and provider cleanup must use
    # the same database, even when subscription IDs collide across queues.
    sent = False
    for org in directory.active_queues():
        if stop.is_set():
            break
        try:
            with current_app.app_context():
                g.db = connect_queue(directory.queue_path(org), expected=org)
                alert = take_alert()
                if alert:
                    deliver(alert)
                    sent = True
        except sqlite3.Error:
            current_app.logger.warning("An organization alert queue is unavailable.")
    return sent


def process_alerts(stop):
    from .maintenance import maintain

    next_heartbeat = next_check = 0
    while not stop.is_set():
        if time.monotonic() >= next_check:
            try:
                maintain()
                next_check = time.monotonic() + 3600
            except Exception:
                try:
                    with directory.directory() as conn:
                        conn.execute("UPDATE worker_status SET maintenance=NULL WHERE id=1")
                except sqlite3.Error:
                    directory.close_directory()
                current_app.logger.error(
                    "Scheduled maintenance failed. Check storage, keys and queue integrity."
                )
                next_check = time.monotonic() + 300
        try:
            if time.monotonic() >= next_heartbeat:
                with directory.directory() as conn:
                    conn.execute("""INSERT INTO worker_status(id,heartbeat) VALUES(1,unixepoch())
                                    ON CONFLICT(id) DO UPDATE SET heartbeat=excluded.heartbeat""")
                next_heartbeat = time.monotonic() + 20
            if send_round(stop):
                continue
        except sqlite3.Error:
            directory.close_directory()
            current_app.logger.warning("Push directory unavailable. Check init-db.")
        stop.wait(1)
