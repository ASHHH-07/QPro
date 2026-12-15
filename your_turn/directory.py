"""Identity directory. Platform accounts have no operational database."""

import hashlib
import hmac
import re
import secrets
import sqlite3
from pathlib import Path

from flask import abort, current_app, g, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from . import db

PLANS = ("Trial", "Standard", "Plus")
LOCAL = "local"
PLATFORM = "platform"
SESSION_HOURS = 12


def directory():
    if "directory" not in g:
        path = Path(current_app.config["DATABASE"]).with_suffix(".directory.sqlite3")
        g.directory = sqlite3.connect(path, timeout=5)
        g.directory.row_factory = sqlite3.Row
        g.directory.execute("PRAGMA foreign_keys = ON")
    return g.directory


def close_directory(error=None):
    if "directory" in g:
        g.pop("directory").close()


def queue_path(org):
    base = Path(current_app.config["DATABASE"])
    if org == LOCAL:
        return base
    if not re.fullmatch("[0-9a-f]{32}", org):
        raise ValueError("Invalid operational workspace")
    return base.parent / (base.stem + "-workspaces") / (org + ".sqlite3")


def initialize(*, allow_bootstrap):
    """Bootstrap once. A password changed online must survive every restart."""
    from . import local_secret

    cfg = current_app.config
    base = Path(cfg["DATABASE"]).parent
    with directory() as conn, current_app.open_resource("directory.sql", mode="r") as schema:
        conn.executescript("BEGIN IMMEDIATE;\n" + schema.read())
        if not conn.execute("SELECT 1 FROM organizations").fetchone():
            if not allow_bootstrap:
                raise RuntimeError("Missing identity directory. Restore the matching backup.")
            conn.executemany(
                "INSERT INTO organizations (id,code,name) VALUES (?,?,?)",
                [(PLATFORM, PLATFORM, "QPro"), (LOCAL, LOCAL, "Local reception")],
            )
            for org, role, name, key, filename in (
                (LOCAL, "staff", "staff", "STAFF_PASSWORD", "staff-password.txt"),
                (LOCAL, "admin", "admin", "LOCAL_ADMIN_PASSWORD", "local-admin-password.txt"),
                (
                    PLATFORM,
                    "super",
                    "superadmin",
                    "SUPER_ADMIN_PASSWORD",
                    "super-admin-password.txt",
                ),
            ):
                password = cfg.get(key) or local_secret(base, filename)
                conn.execute(
                    "INSERT INTO accounts (org,username,role,password) VALUES (?,?,?,?)",
                    (org, name, role, generate_password_hash(password)),
                )
        if conn.execute(
            "SELECT 1 FROM organizations WHERE id NOT IN ('platform','local')"
        ).fetchone():
            # Older public display URLs must never default to an organization's queue.
            disable_public_board(conn)
    for row in directory().execute(
        "SELECT id FROM organizations WHERE id NOT IN ('platform','local')"
    ):
        db.prepare_queue(queue_path(row["id"]), row["id"])


def disable_public_board(conn):
    conn.execute(
        "UPDATE organizations SET display_version=2 WHERE id='local' AND display_version=1"
    )


def active_queues():
    return [
        row[0]
        for row in directory().execute(
            "SELECT id FROM organizations WHERE active=1 AND id!='platform'"
        )
    ]


def bind(org):
    # Use only directory IDs. The caller cannot supply a filename or switch
    # queues halfway through a request.
    if org == PLATFORM or "queue_path" in g:
        abort(403)
    g.queue_path = queue_path(org)
    g.queue_org = org


def public_board():
    if g.actor and g.actor["role"] == "super":
        abort(403)
    row = (
        directory()
        .execute("SELECT 1 FROM organizations WHERE id='local' AND active=1 AND display_version=1")
        .fetchone()
    )
    if not row:
        abort(401, "Open the current room display link from the staff desk.")
    bind(LOCAL)


def display_token(org, version):
    secret = current_app.secret_key
    if isinstance(secret, str):
        secret = secret.encode()
    return hmac.new(secret, f"display/{org}/{version}".encode(), "sha256").hexdigest()


def bind_display():
    match = re.fullmatch(
        r"Bearer (local|[0-9a-f]{32})\.([0-9a-f]{64})", request.headers.get("Authorization", "")
    )
    if not match:
        abort(401)
    org, supplied = match.groups()
    row = (
        directory()
        .execute("SELECT name,display_version FROM organizations WHERE id=? AND active=1", (org,))
        .fetchone()
    )
    if not row or not secrets.compare_digest(supplied, display_token(org, row["display_version"])):
        abort(401)
    bind(org)
    return row["name"]


def bind_ticket():
    match = re.fullmatch(
        r"Bearer (?:([0-9a-f]{32})\.)?([A-Za-z0-9_-]{43})", request.headers.get("Authorization", "")
    )
    if not match:
        abort(401, "Invalid ticket link.")
    org = match[1] or LOCAL
    row = (
        directory()
        .execute("SELECT name FROM organizations WHERE id=? AND active=1", (org,))
        .fetchone()
    )
    if not row:
        abort(401, "Invalid ticket link.")
    bind(org)
    return match[2], row["name"] if match[1] else None


def digest(value):
    return hashlib.sha256(value.encode()).digest()


def actor():
    if not session.get("sid"):
        return None
    return (
        directory()
        .execute(
            """
        SELECT a.id,a.username,a.role,a.org,o.name,o.code,o.display_version
        FROM sessions s JOIN accounts a ON a.id=s.account JOIN organizations o ON o.id=a.org
        WHERE s.digest=? AND s.expires>unixepoch() AND a.enabled=1 AND o.active=1
        """,
            (digest(session["sid"]),),
        )
        .fetchone()
    )


def logout():
    if session.get("sid"):
        with directory() as conn:
            conn.execute("DELETE FROM sessions WHERE digest=?", (digest(session["sid"]),))
    session.clear()


def audit(action, target, *, org=None, username=None):
    directory().execute(
        "INSERT INTO events(org,actor,action,target) VALUES (?,?,?,?)",
        (org or g.actor["org"], username or g.actor["username"], action, target),
    )


def throttle(key):
    # Count attempts before the costly password check, including concurrent requests.
    with directory() as conn:
        conn.execute("DELETE FROM failures WHERE expires<=unixepoch()")
        conn.execute(
            """INSERT INTO failures VALUES (?,1,unixepoch()+300)
                      ON CONFLICT(key) DO UPDATE SET attempts=attempts+1""",
            (key,),
        )
        count = conn.execute("SELECT attempts FROM failures WHERE key=?", (key,)).fetchone()[0]
    if count > 10:
        abort(429, "Too many attempts. Try again in five minutes.")


def authenticate(code, username, password):
    key = digest(f"login/{code}/{username}")
    throttle(key)
    conn = directory()
    row = conn.execute(
        """
        SELECT a.id,a.password,a.enabled,o.active FROM accounts a
        JOIN organizations o ON o.id=a.org WHERE o.code=? AND a.username=?
        """,
        (code, username),
    ).fetchone()
    # Unknown and unclaimed accounts still pay for the same password hash.
    fallback = conn.execute("SELECT password FROM accounts WHERE role='super'").fetchone()[0]
    valid = check_password_hash((row and row["password"]) or fallback, password)
    if not valid or not row or not row["password"] or not row["enabled"] or not row["active"]:
        return False
    sid = secrets.token_urlsafe(32)
    with conn:
        conn.execute("DELETE FROM sessions WHERE expires<=unixepoch()")
        result = conn.execute(
            """
            INSERT INTO sessions (digest,account,expires)
            SELECT ?,a.id,unixepoch()+? FROM accounts a JOIN organizations o ON a.org=o.id
            WHERE a.id=? AND a.enabled=1 AND o.active=1 AND a.password=?
            """,
            (digest(sid), SESSION_HOURS * 3600, row["id"], row["password"]),
        )
        if not result.rowcount:
            return False
        conn.execute("DELETE FROM failures WHERE key=?", (key,))
    session.clear()
    session.update(sid=sid, csrf=secrets.token_urlsafe())
    return True
