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


def directory(*, create=False):
    if "directory" not in g:
        path = Path(current_app.config["DATABASE"]).with_suffix(".directory.sqlite3")
        target = path if create else path.resolve().as_uri() + "?mode=rw"
        g.directory = sqlite3.connect(target, timeout=5, uri=not create)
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
    with (
        directory(create=allow_bootstrap) as conn,
        current_app.open_resource("directory.sql", mode="r") as schema,
    ):
        conn.executescript("BEGIN IMMEDIATE;\n" + schema.read())
        for table, additions in {
            "accounts": [
                "mfa BLOB",
                "pending BLOB",
                "pending_session BLOB",
                "last_step INTEGER DEFAULT 0",
                "recovery BLOB",
                "permissions TEXT DEFAULT 'issue,serve,manage,reset'",
            ],
            "sessions": ["branch TEXT", "started INTEGER", "device TEXT"],
            "worker_status": ["heartbeat INTEGER"],
            "organizations": ["parent TEXT REFERENCES organizations(id)", "until INTEGER"],
        }.items():
            columns = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            for column in additions:
                if column.split()[0] not in columns:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
        conn.execute("""CREATE VIEW IF NOT EXISTS enabled_orgs AS
           SELECT o.*, coalesce(p.plan,o.plan) AS tier,
           CASE WHEN o.parent IS NULL THEN o.until ELSE p.until END AS valid_until
           FROM organizations o LEFT JOIN organizations p ON p.id=o.parent
           WHERE o.active=1 AND (o.parent IS NULL OR p.active=1)""")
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
        if (
            cfg.get("PUBLIC_ORIGIN")
            or conn.execute(
                "SELECT 1 FROM organizations WHERE id NOT IN ('platform','local')"
            ).fetchone()
        ):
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
        row[0] for row in directory().execute("SELECT id FROM enabled_orgs WHERE id!='platform'")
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
        .execute("SELECT name,display_version FROM enabled_orgs WHERE id=?", (org,))
        .fetchone()
    )
    if not row or not secrets.compare_digest(supplied, display_token(org, row["display_version"])):
        abort(401)
    bind(org)
    return row["name"]


def legacy_org(clinic):
    if not re.fullmatch("[a-f0-9]{16}", clinic):
        abort(404)
    row = directory().execute(
        "SELECT org FROM legacy_clinics JOIN enabled_orgs ON id=org WHERE clinic=?", (clinic,)
    ).fetchone()
    if not row:
        abort(404)
    return row["org"]


def bind_ticket():
    match = re.fullmatch(
        r"Bearer (?:([0-9a-f]{32})\.)?([A-Za-z0-9_-]{43})", request.headers.get("Authorization", "")
    )
    if not match:
        abort(401, "Invalid ticket link.")
    clinic = request.view_args.get("clinic")
    if clinic and match[1]:
        abort(401, "Invalid ticket link.")
    org = legacy_org(clinic) if clinic else match[1] or LOCAL
    row = directory().execute("SELECT name FROM enabled_orgs WHERE id=?", (org,)).fetchone()
    if not row:
        abort(401, "Invalid ticket link.")
    bind(org)
    return match[2], row["name"] if org != LOCAL else None


def digest(value):
    return hashlib.sha256(value.encode()).digest()


def actor():
    if not session.get("sid"):
        return None
    return (
        directory()
        .execute(
            """
        SELECT a.id,a.username,a.role,o.id AS org,o.name,o.code,o.display_version,
               o.parent,a.org AS home,a.permissions,o.tier,o.valid_until
        FROM sessions s JOIN accounts a ON a.id=s.account
        JOIN enabled_orgs o ON o.id=coalesce(s.branch,a.org)
        AND (o.id=a.org OR (o.parent=a.org AND a.role='admin'))
        WHERE s.digest=? AND s.expires>unixepoch() AND a.enabled=1 AND o.active=1
        """,
            (digest(session["sid"]),),
        )
        .fetchone()
    )


def rotate_session(conn):
    """Replace the server-side key without extending the original expiry."""
    sid = secrets.token_urlsafe(32)
    if not conn.execute(
        "UPDATE sessions SET digest=? WHERE digest=? AND account=? AND expires>unixepoch()",
        (digest(sid), digest(session["sid"]), g.actor["id"]),
    ).rowcount:
        abort(401)
    session.update(sid=sid, csrf=secrets.token_urlsafe())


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


def throttle(key, *, limit=10):
    # Count attempts before the costly password check, including concurrent requests.
    with directory() as conn:
        conn.execute("DELETE FROM failures WHERE expires<=unixepoch()")
        conn.execute(
            """INSERT INTO failures VALUES (?,1,unixepoch()+300)
                      ON CONFLICT(key) DO UPDATE SET attempts=attempts+1""",
            (key,),
        )
        count = conn.execute("SELECT attempts FROM failures WHERE key=?", (key,)).fetchone()[0]
    if count > limit:
        abort(429, "Too many attempts. Try again in five minutes.")


def authenticate(code, username, password):
    network = digest(f"sign-in/{request.remote_addr}")
    throttle(network, limit=100)
    key = digest(f"login/{code}/{username}")
    throttle(key)
    conn = directory()
    row = conn.execute(
        """
        SELECT a.id,a.password,a.enabled,o.active,a.mfa,a.last_step FROM accounts a
        JOIN enabled_orgs o ON o.id=a.org WHERE o.code=? AND a.username=?
        """,
        (code, username),
    ).fetchone()
    # Unknown and unclaimed accounts still pay for the same password hash.
    fallback = conn.execute("SELECT password FROM accounts WHERE role='super'").fetchone()[0]
    valid = check_password_hash((row and row["password"]) or fallback, password)
    if not valid or not row or not row["password"] or not row["enabled"] or not row["active"]:
        return False
    step = None
    if row["mfa"]:
        from .security import valid_step

        step = valid_step(row, request.form.get("otp", ""))
        if step is None:
            return False
    sid = secrets.token_urlsafe(32)
    with conn:
        conn.execute("DELETE FROM sessions WHERE expires<=unixepoch()")
        if (
            step is not None
            and not conn.execute(
                "UPDATE accounts SET last_step=? WHERE id=? AND mfa=? AND last_step<?",
                (step, row["id"], row["mfa"], step),
            ).rowcount
        ):
            return False
        result = conn.execute(
            """
            INSERT INTO sessions (digest,account,expires,started,device)
            SELECT ?,a.id,unixepoch()+?,unixepoch(),? FROM accounts a JOIN enabled_orgs o ON a.org=o.id
            WHERE a.id=? AND a.enabled=1 AND o.active=1 AND a.password=? AND a.mfa IS ?
        """,
            (
                digest(sid),
                SESSION_HOURS * 3600,
                request.user_agent.string[:120],
                row["id"],
                row["password"],
                row["mfa"],
            ),
        )
        if not result.rowcount:
            return False
        conn.execute("DELETE FROM failures WHERE key=?", (key,))
        conn.execute("UPDATE failures SET attempts=max(attempts-1,0) WHERE key=?", (network,))
        audit(
            "Signed in",
            username,
            org=conn.execute("SELECT org FROM accounts WHERE id=?", (row["id"],)).fetchone()[0],
            username=username,
        )
    session.clear()
    session.update(sid=sid, csrf=secrets.token_urlsafe())
    return True
