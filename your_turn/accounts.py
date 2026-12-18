"""Sign-in and owner-only provisioning for independent clinic queues."""

import hmac
import re
import secrets
import sqlite3

from flask import abort, current_app, g, session
from werkzeug.security import check_password_hash, generate_password_hash

from . import db


def _account(username):
    if username == "owner":
        password = current_app.config["OWNER_PASSWORD"]
        if not password:
            return None
        return {"username": username, "password": password, "version": 1}
    row = db.directory().execute(
        """SELECT username, clinic, name, password_hash, version FROM staff_accounts
           JOIN clinics ON clinics.key = clinic WHERE username = ? AND enabled = 1""",
        (username,),
    ).fetchone()
    if row is None:
        return None
    account = dict(row)
    if row["password_hash"] is None:
        account["password"] = current_app.config["STAFF_PASSWORD"]
    return account


def _stamp(account):
    # Also revoke sessions after rotating a server-managed password.
    value = f'{account["username"]}:{account["version"]}:{account.get("password", "")}'
    return hmac.digest(current_app.secret_key.encode(), value.encode(), "sha256").hex()


def sign_in(username, password):
    account = _account(username.strip().lower())
    if not account or not password:
        return False
    if "password" in account:
        valid = secrets.compare_digest(password.encode(), account["password"].encode())
    else:
        valid = check_password_hash(account["password_hash"], password)
    if not valid:
        return False
    session.clear()
    session.update(username=account["username"], stamp=_stamp(account), csrf=secrets.token_urlsafe())
    return True


def restore():
    username = session.get("username")
    if not username:
        return None
    account = _account(username)
    if not account or not secrets.compare_digest(_stamp(account), session.get("stamp", "")):
        session.clear()
        return None
    if username == "owner":
        return "owner"
    g.clinic_key = account["clinic"]
    g.clinic_name = account["name"]
    return "staff"


def select_public_clinic(key):
    row = db.directory().execute("SELECT name FROM clinics WHERE key = ?", (key,)).fetchone()
    if row is None:
        abort(404)
    g.clinic_key = key
    g.clinic_name = row["name"]


def list_clinics():
    connection = db.directory()
    clinics = {row["key"]: dict(row, users=[]) for row in connection.execute(
        "SELECT key, name FROM clinics ORDER BY rowid"
    )}
    for row in connection.execute(
        "SELECT clinic, username, enabled FROM staff_accounts ORDER BY username"
    ):
        clinics[row["clinic"]]["users"].append(row)
    return list(clinics.values())


def _password(form):
    password = form.get("password", "")
    if not 12 <= len(password) <= 128 or not password.strip():
        raise ValueError("Use a password of 12 to 128 characters.")
    if password != form.get("confirm"):
        raise ValueError("The passwords do not match.")
    return generate_password_hash(password)


def manage(form):
    action = form.get("action")
    key = form.get("clinic")
    username = form.get("username", "").strip().lower()
    connection = db.directory()
    if action in ("create", "rename"):
        name = db.clean_label(form.get("name", ""))
        try:
            if action == "create":
                db.create_clinic(secrets.token_hex(8), name)
                return f"{name} created. Add staff below."
            with connection:
                result = connection.execute("UPDATE clinics SET name = ? WHERE key = ?", (name, key))
                if not result.rowcount:
                    abort(404)
            return "Clinic name updated."
        except sqlite3.IntegrityError:
            raise ValueError("That clinic name is already in use.") from None
    if action == "add":
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,31}", username) or username == "owner":
            raise ValueError("Choose a valid username. The name owner is reserved.")
        if not connection.execute("SELECT 1 FROM clinics WHERE key = ?", (key,)).fetchone():
            abort(404)
        try:
            hashed = _password(form)
            with connection:
                connection.execute(
                    "INSERT INTO staff_accounts (username, clinic, password_hash) VALUES (?, ?, ?)",
                    (username, key, hashed),
                )
        except sqlite3.IntegrityError:
            raise ValueError("That username is already in use.") from None
        return f"Staff account {username} added."
    with connection:
        if action == "password":
            result = connection.execute(
                """UPDATE staff_accounts SET password_hash = ?, version = version + 1
                   WHERE username = ? AND clinic = ?""", (_password(form), username, key),
            )
        elif action in ("enable", "disable"):
            result = connection.execute(
                """UPDATE staff_accounts SET enabled = ?, version = version + 1
                   WHERE username = ? AND clinic = ?""", (action == "enable", username, key),
            )
        else:
            abort(400)
        if not result.rowcount:
            abort(404)
    return f"Account {username} updated."
