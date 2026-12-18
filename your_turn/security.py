"""Password recovery and active session controls."""

import secrets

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
from werkzeug.security import check_password_hash

from . import directory as auth
from .accounts import field, new_password, start_change

bp = Blueprint("security", __name__)


def check_current(conn, uid):
    row = conn.execute("SELECT password FROM accounts WHERE id=? AND enabled=1", (uid,)).fetchone()
    if (
        not row
        or not row["password"]
        or not check_password_hash(row["password"], request.form.get("current", ""))
    ):
        abort(400, "Check the current password.")
    return row["password"]


@bp.route("/recover", methods=["GET", "POST"])
def recover():
    if g.actor:
        return redirect("/security")
    session.setdefault("csrf", secrets.token_urlsafe())
    if request.method == "GET":
        return render_template("recover.html")
    code = field("organization").lower()
    username = field("username").lower()
    auth.throttle(auth.digest(f"recover/{request.remote_addr}"), limit=100)
    auth.throttle(auth.digest(f"recovery/{code}/{username}"))
    conn = auth.directory()
    key = auth.digest(field("recovery"))
    row = conn.execute(
        """SELECT a.id,a.org FROM accounts a JOIN enabled_orgs o ON a.org=o.id
                  WHERE o.code=? AND a.username=? AND a.enabled AND a.recovery=?""",
        (code, username, key),
    ).fetchone()
    if not row:
        abort(400, "Invalid or used recovery details.")
    password = new_password()
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if not conn.execute(
            """UPDATE accounts SET password=?,recovery=NULL
                        WHERE id=? AND recovery=? AND enabled=1""",
            (password, row["id"], key),
        ).rowcount:
            abort(409)
        conn.execute("DELETE FROM sessions WHERE account=?", (row["id"],))
        auth.audit("Recovered account", username, org=row["org"], username=username)
    session.clear()
    flash("Sign in with the new password. Generate a new recovery code in Account security.")
    return redirect("/login", 303)


@bp.route("/security", methods=["GET", "POST"])
def security():
    if not g.actor:
        abort(401)
    conn = auth.directory()
    uid = g.actor["id"]
    current = auth.digest(session["sid"])
    if request.method == "GET":
        return render_template(
            "security.html",
            devices=conn.execute(
                """SELECT device,datetime(expires,'unixepoch') AS expiry,
             digest=? AS current FROM sessions WHERE account=? AND expires>unixepoch() ORDER BY expires DESC""",
                (current, uid),
            ),
            status=conn.execute(
                "SELECT recovery IS NOT NULL AS saved FROM accounts WHERE id=?",
                (uid,),
            ).fetchone(),
        )
    action = field("action")
    auth.throttle(auth.digest(f"security/{uid}"))
    if action not in ("recovery", "revoke"):
        abort(400)
    check_current(conn, uid)
    with start_change():
        if action == "recovery":
            recovery = secrets.token_urlsafe(32)
            conn.execute("UPDATE accounts SET recovery=? WHERE id=?", (auth.digest(recovery), uid))
        conn.execute("DELETE FROM sessions WHERE account=? AND digest<>?", (uid, current))
        auth.rotate_session(conn)
        auth.audit("Account security · " + action, g.actor["username"], org=g.actor["home"])
    if action == "recovery":
        return render_template("security.html", code=recovery)
    flash("Security settings updated. Other sessions ended.")
    return redirect(url_for(".security"), 303)
