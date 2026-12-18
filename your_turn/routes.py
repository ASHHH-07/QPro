import re
import secrets
import sqlite3

import segno
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.exceptions import HTTPException

from . import accounts, db, push

bp = Blueprint("main", __name__)


@bp.before_request
def protect_staff():
    staff_api = request.path.startswith("/api/staff/")
    endpoint = request.endpoint
    if staff_api or endpoint in ("main.staff", "main.logout", "main.clinics", "main.login"):
        role = accounts.restore()
        if endpoint == "main.login" and role:
            return redirect(url_for(".clinics" if role == "owner" else ".staff"))
        if not role and endpoint in ("main.staff", "main.clinics") and request.method != "POST":
            return redirect(url_for(".login"))
        if not role and endpoint != "main.login":
            abort(401, "Please sign in again.")
        if endpoint == "main.clinics" and role != "owner":
            abort(403)
        if role == "owner" and endpoint == "main.staff":
            return redirect(url_for(".clinics"))
        if staff_api and role != "staff":
            abort(401, "Please sign in again.")
        # Another tab may have switched accounts since the desk was rendered.
        if staff_api and request.headers.get("X-Desk-User", session["username"]) != session["username"]:
            abort(401, "Session changed.")
    elif endpoint in ("main.board", "main.board_data", "main.ticket", "main.ticket_data",
                       "main.ticket_push"):
        accounts.select_public_clinic(request.view_args.pop("clinic", ""))
    if request.method == "POST":
        expected = session.get("csrf")
        supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf", "")
        if not expected or not secrets.compare_digest(
            expected.encode(), supplied.encode()
        ):
            abort(403, "Session changed. Refresh the page and try again.")


@bp.after_app_request
def response_headers(response):
    if current_app.config.get("PUBLIC_ORIGIN") and request.is_secure:
        response.headers["Strict-Transport-Security"] = "max-age=86400"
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
    if request.method == "POST":
        if accounts.sign_in(request.form.get("username", ""), request.form.get("password", "")):
            return redirect(url_for(".clinics" if session["username"] == "owner" else ".staff"), 303)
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


@bp.route("/clinics", methods=["GET", "POST"])
def clinics():
    if request.method == "POST":
        try:
            flash(accounts.manage(request.form), "success")
        except ValueError as exc:
            flash(str(exc), "error")
        return redirect(url_for(".clinics"), 303)
    return render_template("clinics.html", clinics=accounts.list_clinics())


@bp.get("/board/<clinic>")
@bp.get("/board")
def board():
    return render_template("board.html", **db.board())


@bp.get("/ticket/<clinic>")
@bp.get("/ticket")
def ticket():
    return render_template("ticket.html")


@bp.get("/ticket-worker.js")
def ticket_worker():
    return current_app.send_static_file("ticket-worker.js")


@bp.get("/api/board/<clinic>")
@bp.get("/api/board")
def board_data():
    snapshot = db.board()
    return {"calls": snapshot["calls"]}, {"X-Queue-Run": str(snapshot["run"])}


def ticket_token():
    match = re.fullmatch(
        r"Bearer ([A-Za-z0-9_-]{43})", request.headers.get("Authorization", "")
    )
    if not match:
        abort(401, "Invalid ticket link.")
    return match[1]


@bp.get("/api/ticket/<clinic>")
@bp.get("/api/ticket")
def ticket_data():
    row = db.find_ticket(ticket_token())
    if row is None:
        abort(401, "This ticket link is invalid or expired. Please ask reception for help.")
    return row


@bp.route("/api/ticket/<clinic>/push", methods=["GET", "PUT", "DELETE"])
@bp.route("/api/ticket/push", methods=["GET", "PUT", "DELETE"])
def ticket_push():
    token = ticket_token()
    if request.method in ("GET", "HEAD"):
        return push.settings(token, request.headers.get("X-Subscription-ID"))
    body = request.get_json(silent=True)
    push.update(
        token, body, remove=request.method == "DELETE",
        existing_only=request.if_match.star_tag,
    )
    return "", 204


@bp.get("/api/staff/queue")
def staff_queue():
    return db.queue()


@bp.post("/api/staff/queue/reset")
def reset_queue():
    revision = staff_data().get("revision")
    if type(revision) is not int or not 0 <= revision < 2**63:
        abort(400, "Invalid request.")
    db.reset_queue(revision)
    return "", 204


@bp.post("/api/staff/tickets")
def issue():
    data = staff_data()
    category = data.get("category")
    number, token = db.issue(category, data.get("run"))
    origin = current_app.config.get("PUBLIC_ORIGIN") or request.host_url.rstrip("/")
    link = origin + url_for(".ticket", clinic=g.clinic_key or None, _anchor=token)
    # Keep the bearer link inside the no-store response. No QR service or URL logs.
    return {
        "number": number,
        "category": category or "Normal",
        "link": link,
        "qr": segno.make_qr(link, error="m").png_data_uri(scale=6),
    }, 201


def validate_id(value):
    if not 0 < value <= 2**63 - 1:
        abort(404)


def staff_data():
    data = request.get_json(silent=True) if request.get_data() else {}
    if not isinstance(data, dict):
        abort(400, "Invalid request.")
    return data


@bp.post("/api/staff/counters")
@bp.post("/api/staff/counters/<int:counter_id>/<any(rename,delete):action>")
def manage_counter(counter_id=None, action=None):
    data = staff_data()
    if action == "rename" and not ("name" in data or "category" in data):
        abort(400, "Invalid counter settings.")
    try:
        if counter_id is None:
            return db.add_counter(data.get("name"), data.get("category", "Normal")), 201
        validate_id(counter_id)
        db.change_counter(counter_id, data, remove=action == "delete")
        return "", 204
    except LookupError:
        abort(404, "Counter not found.")
    except ValueError as exc:
        abort(400, str(exc))


@bp.post("/api/staff/counters/<int:counter_id>/call-next")
def call_next(counter_id):
    validate_id(counter_id)
    try:
        data = staff_data()
        return db.call_next(counter_id, data.get("category"), data.get("run"))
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
