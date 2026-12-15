"""Organization provisioning and access management. No queue reads here."""

import re
import secrets
import sqlite3

from flask import (
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from . import db
from . import directory as identities

bp = Blueprint("accounts", __name__)


def field(name):
    return request.form.get(name, "").strip()


def identifier(key):
    value = field(key).lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{2,31}", value):
        abort(
            400,
            "Use 3–32 letters, numbers, hyphens or underscores, starting with a letter or number.",
        )
    return value


def new_password():
    password = request.form.get("password", "")
    if not 14 <= len(password) <= 128 or len(password.strip()) < 14:
        abort(400, "Choose a password with 14–128 characters.")
    if password != request.form.get("confirm"):
        abort(400, "Passwords do not match.")
    return generate_password_hash(password)


def require(role):
    if not g.actor or g.actor["role"] != role:
        abort(403)


def home():
    return url_for("accounts.platform" if g.actor["role"] == "super" else "main.staff")


@bp.before_request
def authorize():
    if request.endpoint == "accounts.activate":
        return
    if not g.actor:
        if request.method == "GET":
            return redirect(url_for("main.login"))
        abort(401)
    if request.endpoint in ("accounts.platform", "accounts.organization"):
        require("super")
    elif request.endpoint in ("accounts.team", "accounts.member", "accounts.rotate"):
        require("admin")
    elif request.endpoint != "accounts.password":
        abort(403)


def start_change():
    conn = identities.directory()
    conn.execute("BEGIN IMMEDIATE")
    if not identities.actor():
        abort(401)
    return conn


def invite(conn, org, username, role, *, replace=False):
    code = secrets.token_urlsafe(32)
    if replace:
        changed = conn.execute(
            """
            UPDATE accounts SET invite=?,expires=unixepoch()+86400,enabled=1
            WHERE org=? AND username=? AND role=? AND password IS NULL
            """,
            (identities.digest(code), org, username, role),
        )
        if not changed.rowcount:
            abort(409, "This invitation has already been claimed.")
    else:
        conn.execute(
            """
            INSERT INTO accounts(org,username,role,invite,expires)
            VALUES (?,?,?,?,unixepoch()+86400)
            """,
            (org, username, role, identities.digest(code)),
        )
    return code


def invitation(code, username, organization):
    return render_template(
        "invitation.html", code=code, username=username, organization=organization
    )


@bp.route("/activate", methods=["GET", "POST"])
def activate():
    if g.actor:
        return redirect(home())
    session.setdefault("csrf", secrets.token_urlsafe())
    if request.method == "GET":
        return render_template("activate.html")
    value = identities.digest(field("invite"))
    conn = identities.directory()
    lookup = """SELECT a.id,a.username,a.org FROM accounts a JOIN organizations o ON a.org=o.id
                WHERE a.invite=? AND a.expires>unixepoch() AND a.enabled=1 AND o.active=1
                AND a.password IS NULL AND a.role!='super'"""
    if not conn.execute(lookup, (value,)).fetchone():
        abort(400, "Invalid or expired setup code. Ask for a new invitation.")
    password = new_password()
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(lookup, (value,)).fetchone()
        if not row:
            abort(400, "Invalid or expired setup code.")
        conn.execute(
            "UPDATE accounts SET password=?, invite=NULL, expires=NULL WHERE id=?",
            (password, row["id"]),
        )
        identities.audit(
            "Activated account", row["username"], org=row["org"], username=row["username"]
        )
    session.clear()
    flash("Your account is ready. Sign in with your organization code and username.")
    return redirect(url_for("main.login"), 303)


def events():
    return (
        identities.directory()
        .execute(
            """
        SELECT actor,action,target,datetime(created_at,'unixepoch') AS at
        FROM events WHERE org=? ORDER BY id DESC LIMIT 25
        """,
            (g.actor["org"],),
        )
        .fetchall()
    )


@bp.route("/platform", methods=["GET", "POST"])
def platform():
    if request.method == "GET":
        organizations = (
            identities.directory()
            .execute("""
            SELECT o.code,o.name,o.plan,o.active,a.password IS NULL AS pending
            FROM organizations o JOIN accounts a ON a.org=o.id AND a.role='admin'
            WHERE o.id!='platform' ORDER BY o.created_at DESC,o.code
        """)
            .fetchall()
        )
        return render_template(
            "platform.html", organizations=organizations, plans=identities.PLANS, events=events()
        )
    slug = identifier("code")
    try:
        name = db.clean_label(field("name"))
    except ValueError as exc:
        abort(400, str(exc))
    org = secrets.token_hex(16)
    with start_change() as conn:
        try:
            conn.execute("INSERT INTO organizations(id,code,name) VALUES(?,?,?)", (org, slug, name))
        except sqlite3.IntegrityError:
            abort(409, "That organization code is already in use.")
        code = invite(conn, org, "admin", "admin")
        identities.disable_public_board(conn)
        identities.audit("Created organization", slug)
        db.prepare_queue(identities.queue_path(org), org, create=True)
    return invitation(code, "admin", slug)


@bp.post("/platform/<slug>")
def organization(slug):
    action = field("action")
    with start_change() as conn:
        row = conn.execute(
            "SELECT id,active FROM organizations WHERE code=? AND id!='platform'", (slug,)
        ).fetchone()
        if not row:
            abort(404)
        org = row["id"]
        if action == "invite" and row["active"] and org != identities.LOCAL:
            code = invite(conn, org, "admin", "admin", replace=True)
            identities.audit("Reissued initial invitation", slug)
            return invitation(code, "admin", slug)
        if action in ("suspend", "resume"):
            active = int(action == "resume")
            if field("confirm") != slug or row["active"] == active:
                abort(409, "Check the organization code and current access status.")
            conn.execute(
                "UPDATE organizations SET active=?,display_version=display_version+1 WHERE id=?",
                (active, org),
            )
            if not active:
                conn.execute(
                    "DELETE FROM sessions WHERE account IN (SELECT id FROM accounts WHERE org=?)",
                    (org,),
                )
                conn.execute("UPDATE accounts SET invite=NULL,expires=NULL WHERE org=?", (org,))
            identities.audit("Resumed access" if active else "Suspended access", slug)
        elif action == "plan" and field("plan") in identities.PLANS:
            conn.execute("UPDATE organizations SET plan=? WHERE id=?", (field("plan"), org))
            identities.audit("Changed plan to " + field("plan"), slug)
        else:
            abort(400)
    flash("Organization updated.")
    return redirect(url_for(".platform"), 303)


@bp.route("/team", methods=["GET", "POST"])
def team():
    org = g.actor["org"]
    if request.method == "GET":
        members = (
            identities.directory()
            .execute(
                """
            SELECT id,username,enabled,password IS NOT NULL AS claimed,
                   expires>unixepoch() AS pending FROM accounts
            WHERE org=? AND role='staff' ORDER BY username
            """,
                (org,),
            )
            .fetchall()
        )
        return render_template("team.html", members=members, events=events())
    username = identifier("username")
    with start_change() as conn:
        try:
            code = invite(conn, org, username, "staff")
        except sqlite3.IntegrityError:
            abort(409, "That username is already in use.")
        identities.audit("Invited staff", username)
    return invitation(code, username, g.actor["code"])


@bp.post("/team/<int:account>")
def member(account):
    org = g.actor["org"]
    action = field("action")
    if account > 2**63 - 1:
        abort(404)
    with start_change() as conn:
        row = conn.execute(
            """
            SELECT username FROM accounts WHERE id=? AND org=? AND role='staff'
            """,
            (account, org),
        ).fetchone()
        if not row:
            abort(404)
        username = row["username"]
        if field("confirm") != username or action not in ("disable", "invite"):
            abort(400, "Confirm the staff username.")
        conn.execute("DELETE FROM sessions WHERE account=?", (account,))
        conn.execute(
            """UPDATE accounts SET enabled=0,password=NULL,invite=NULL,expires=NULL
                        WHERE id=? AND org=?""",
            (account, org),
        )
        if action == "invite":
            code = invite(conn, org, username, "staff", replace=True)
            identities.audit("Reset staff access", username)
            return invitation(code, username, g.actor["code"])
        identities.audit("Disabled staff", username)
    flash("Staff access disabled. All their sessions have ended.")
    return redirect(url_for(".team"), 303)


@bp.post("/team/display")
def rotate():
    if field("confirm") != g.actor["code"]:
        abort(400, "Confirm your organization code.")
    with start_change() as conn:
        conn.execute(
            "UPDATE organizations SET display_version=display_version+1 WHERE id=?",
            (g.actor["org"],),
        )
        identities.audit("Replaced room display link", g.actor["code"])
    flash("Previous display links have stopped working. Open the new one from the desk.")
    return redirect(url_for(".team"), 303)


@bp.route("/password", methods=["GET", "POST"])
def password():
    if request.method == "GET":
        return render_template("password.html")
    conn = identities.directory()
    account = g.actor["id"]
    identities.throttle(identities.digest(f"password/{account}"))
    previous = conn.execute("SELECT password FROM accounts WHERE id=?", (account,)).fetchone()[0]
    if not previous or not check_password_hash(previous, request.form.get("current", "")):
        abort(400, "Incorrect current password.")
    hashed = new_password()
    with start_change():
        conn.execute("UPDATE accounts SET password=? WHERE id=?", (hashed, account))
        conn.execute("DELETE FROM sessions WHERE account=?", (account,))
        identities.audit("Changed password", g.actor["username"])
    session.clear()
    flash("Password changed. Sign in again on each device.")
    return redirect(url_for("main.login"), 303)
