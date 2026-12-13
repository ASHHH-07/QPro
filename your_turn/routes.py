import re
import secrets
import sqlite3

import segno
from flask import (
    Blueprint,
    abort,
    current_app,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.exceptions import HTTPException

from . import db

bp = Blueprint("main", __name__)


@bp.before_request
def protect_staff():
    protected = request.path.startswith("/api/staff/") or request.endpoint in (
        "main.staff",
        "main.logout",
    )
    if protected and not session.get("staff"):
        if request.endpoint == "main.staff":
            return redirect(url_for(".login"))
        abort(401, "Please sign in again.")
    if request.method == "POST":
        expected = session.get("csrf")
        supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf", "")
        if not expected or not secrets.compare_digest(
            expected.encode(), supplied.encode()
        ):
            abort(403, "Session changed. Refresh the page and try again.")


@bp.after_app_request
def response_headers(response):
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; base-uri 'none'; "
        "form-action 'self'; frame-ancestors 'none'; object-src 'none'"
    )
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@bp.app_errorhandler(HTTPException)
def http_error(error):
    if request.path.startswith("/api/"):
        response = error.get_response()
        response.data = current_app.json.dumps({"error": error.description})
        response.content_type = "application/json"
        return response
    return error


@bp.errorhandler(db.QueueConflict)
def queue_conflict(error):
    return {"error": str(error)}, 409


@bp.errorhandler(sqlite3.OperationalError)
def database_unavailable(error):
    current_app.logger.error("Queue database unavailable: %s", error)
    abort_message = "Queue unavailable. Refresh before trying again."
    if request.path.startswith("/api/"):
        return {"error": abort_message}, 503
    return abort_message, 503


@bp.get("/")
def index():
    return redirect(url_for(".staff"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("staff"):
        return redirect(url_for(".staff"))
    if request.method == "POST":
        password = request.form.get("password", "").encode()
        if (
            secrets.compare_digest(
                password, current_app.config["STAFF_PASSWORD"].encode()
            )
            and request.form.get("username") == "staff"
        ):
            session.clear()
            session.update(staff=True, csrf=secrets.token_urlsafe())
            return redirect(url_for(".staff"), 303)
        return render_template(
            "login.html", error="Incorrect username or password."
        ), 401
    session.setdefault("csrf", secrets.token_urlsafe())
    return render_template("login.html")


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for(".login"), 303)


@bp.get("/staff")
def staff():
    return render_template("staff.html", **db.queue())


@bp.get("/board")
def board():
    return render_template("board.html", **db.board())


@bp.get("/ticket")
def ticket():
    return render_template("ticket.html")


@bp.get("/api/board")
def board_data():
    return db.board()


@bp.get("/api/ticket")
def ticket_data():
    match = re.fullmatch(
        r"Bearer ([A-Za-z0-9_-]{43})", request.headers.get("Authorization", "")
    )
    row = db.find_ticket(match[1]) if match else None
    if row is None:
        abort(
            401,
            "This ticket link is invalid or expired. Please ask reception for help.",
        )
    return dict(row)


@bp.get("/api/staff/queue")
def staff_queue():
    return db.queue()


@bp.post("/api/staff/tickets")
def issue():
    number, token = db.issue()
    link = url_for(".ticket", _external=True, _anchor=token)
    # Keep the bearer link inside the no-store response. No QR service or URL logs.
    return {
        "number": number,
        "link": link,
        "qr": segno.make_qr(link, error="m").png_data_uri(scale=6),
    }, 201


def validate_id(value):
    if not 0 < value <= 2**63 - 1:
        abort(404)


@bp.post("/api/staff/counters/<int:counter_id>/call-next")
def call_next(counter_id):
    validate_id(counter_id)
    try:
        return db.call_next(counter_id)
    except LookupError:
        abort(404, "Counter not found.")


@bp.post("/api/staff/tickets/<int:ticket_id>/close")
def close(ticket_id):
    validate_id(ticket_id)
    try:
        db.close_ticket(ticket_id)
    except LookupError:
        abort(404, "Ticket not found.")
    return "", 204
