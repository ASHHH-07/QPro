"""Account controls. Recovery and authenticator keys never enter a session cookie."""

import base64
import hashlib
import secrets
import time

import pyotp
import segno
from cryptography.fernet import Fernet
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from . import directory as auth
from .accounts import field, new_password, start_change

bp = Blueprint("security", __name__)


def vault():
    key = current_app.secret_key
    if isinstance(key, str):
        key = key.encode()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"qpro/totp/v1/" + key).digest()))


def valid_step(account, code):
    if not code.isascii() or not code.isdigit() or len(code) != 6:
        return None
    otp = pyotp.TOTP(vault().decrypt(account["mfa"]).decode())
    step = int(time.time()) // 30
    for tick in (step, step - 1, step + 1):
        if tick > account["last_step"] and secrets.compare_digest(otp.at(tick * 30), code):
            return tick
    return None


@bp.route("/recover", methods=["GET", "POST"])
def recover():
    from flask import request

    if g.actor:
        return redirect("/security")
    session.setdefault("csrf", secrets.token_urlsafe())
    if request.method == "GET":
        return render_template("recover.html")
    code = field("organization").lower()
    username = field("username").lower()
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
            """UPDATE accounts SET password=?,recovery=NULL,mfa=NULL,pending=NULL,last_step=0
                        WHERE id=? AND recovery=? AND enabled=1""",
            (password, row["id"], key),
        ).rowcount:
            abort(409)
        conn.execute("DELETE FROM sessions WHERE account=?", (row["id"],))
        auth.audit("Recovered account", username, org=row["org"], username=username)
    session.clear()
    flash("Sign in with the new password. Set up your authenticator and a new recovery code.")
    return redirect("/login", 303)


@bp.route("/security", methods=["GET", "POST"])
def security():
    from flask import request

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
                "SELECT mfa IS NOT NULL AS active,recovery IS NOT NULL AS saved FROM accounts WHERE id=?",
                (uid,),
            ).fetchone(),
        )
    action = field("action")
    auth.throttle(auth.digest(f"security/{uid}"))
    row = conn.execute("SELECT * FROM accounts WHERE id=?", (uid,)).fetchone()
    if not check_password_hash(row["password"], request.form.get("current", "")):
        abort(400, "Check the current password.")
    step = valid_step(row, field("otp")) if row["mfa"] else None
    if row["mfa"] and step is None:
        abort(400, "Enter a fresh authenticator code.")
    result = {}
    with start_change():
        if (
            row["mfa"]
            and not conn.execute(
                "UPDATE accounts SET last_step=? WHERE id=? AND mfa=? AND last_step<?",
                (step, uid, row["mfa"], step),
            ).rowcount
        ):
            abort(409)
        if action == "enroll" and not row["mfa"]:
            seed = pyotp.random_base32()
            uri = pyotp.TOTP(seed).provisioning_uri(
                g.actor["code"] + "/" + g.actor["username"], issuer_name="QPro"
            )
            conn.execute(
                "UPDATE accounts SET pending=? WHERE id=?", (vault().encrypt(seed.encode()), uid)
            )
            result = dict(qr=segno.make_qr(uri).png_data_uri(scale=4), seed=seed)
        elif action == "confirm" and not row["mfa"] and row["pending"]:
            tick = valid_step({"mfa": row["pending"], "last_step": 0}, field("otp"))
            if (
                not tick
                or not conn.execute(
                    """UPDATE accounts SET mfa=pending,pending=NULL,last_step=?
                    WHERE id=? AND pending=? AND mfa IS NULL""",
                    (tick, uid, row["pending"]),
                ).rowcount
            ):
                abort(400, "The code did not match. Start setup again.")
        elif action == "disable" and row["mfa"]:
            conn.execute("UPDATE accounts SET mfa=NULL,pending=NULL,last_step=0 WHERE id=?", (uid,))
        elif action not in ("recovery", "revoke"):
            abort(400)
        if action in ("confirm", "recovery"):
            recovery = secrets.token_urlsafe(32)
            conn.execute("UPDATE accounts SET recovery=? WHERE id=?", (auth.digest(recovery), uid))
            result = dict(code=recovery)
        if action != "enroll":
            conn.execute("DELETE FROM sessions WHERE account=? AND digest<>?", (uid, current))
        auth.audit("Account security · " + action, g.actor["username"], org=g.actor["home"])
    if result:
        return render_template("security.html", **result)
    flash("Security settings updated. Other sessions ended.")
    return redirect(url_for(".security"), 303)
