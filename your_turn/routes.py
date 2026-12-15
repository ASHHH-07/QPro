import secrets
import sqlite3

import segno
from flask import (
    Blueprint,
    abort,
    current_app,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.exceptions import HTTPException

from . import accounts, db, directory, push

bp = Blueprint("main", __name__)


@bp.before_app_request
def protect_sessions():
    if request.endpoint in (None, "static"):
        return
    g.actor = directory.actor()
    if request.blueprint == "main":
        public = {"main.index", "main.login", "main.board", "main.board_data",
                  "main.display", "main.display_data", "main.ticket", "main.ticket_data",
                  "main.ticket_push", "main.ticket_worker"}
        if request.endpoint not in public:
            if not g.actor:
                if request.endpoint == "main.staff":
                    return redirect(url_for(".login"))
                abort(401, "Please sign in again.")
            if request.endpoint != "main.logout":
                if g.actor["role"] not in ("admin", "staff"):
                    abort(403)
                directory.bind(g.actor["org"])
                # A different organization may have signed in from a second tab.
                tab = request.headers.get("X-Desk-Session")
                if tab is not None and tab != session.get("csrf"):
                    abort(401)
    if request.method == "POST":
        expected = session.get("csrf")
        supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf", "")
        if not expected or not secrets.compare_digest(expected.encode(), supplied.encode()):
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
    if request.blueprint == "accounts":
        return render_template("problem.html", message=error.description), error.code
    return error


@bp.errorhandler(db.QueueConflict)
def queue_conflict(error):
    return {"error": str(error)}, 409


@bp.app_errorhandler(sqlite3.OperationalError)
def database_unavailable(error):
    current_app.logger.error("Queue database unavailable: %s", error)
    abort_message = "Queue unavailable. Refresh before trying again."
    if request.path.startswith("/api/"):
        return {"error": abort_message}, 503
    return abort_message, 503


@bp.get("/")
def index():
    return redirect(accounts.home() if g.actor else url_for(".login"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.actor:
        return redirect(accounts.home())
    if request.method == "POST":
        code = request.form.get("organization", "").strip().lower() or directory.LOCAL
        username = request.form.get("username", "").strip().lower()
        if directory.authenticate(code, username, request.form.get("password", "")):
            g.actor = directory.actor()
            return redirect(accounts.home(), 303)
        return render_template("login.html", error="Incorrect username or password."), 401
    session.setdefault("csrf", secrets.token_urlsafe())
    return render_template("login.html")


@bp.post("/logout")
def logout():
    directory.logout()
    return redirect(url_for(".login"), 303)


@bp.get("/staff")
def staff():
    org = g.actor["org"]
    display = org + "." + directory.display_token(org, g.actor["display_version"])
    return render_template("staff.html", display_link=url_for(".display", _anchor=display), **db.queue())


@bp.get("/board")
def board():
    directory.public_board()
    return render_template("board.html", **db.board())


@bp.get("/display")
def display():
    return render_template("board.html", private=True, calls=[], series=0)


@bp.get("/api/display")
def display_data():
    name = directory.bind_display()
    snapshot = db.board()
    return {"calls": snapshot["calls"], "organization": name}, {"X-Ticket-Series": str(snapshot["series"])}


@bp.get("/ticket")
def ticket():
    return render_template("ticket.html")


@bp.get("/ticket-worker.js")
def ticket_worker():
    return current_app.send_static_file("ticket-worker.js")


@bp.get("/api/board")
def board_data():
    directory.public_board()
    snapshot = db.board()
    return {"calls": snapshot["calls"]}, {"X-Ticket-Series": str(snapshot["series"])}


@bp.get("/api/ticket")
def ticket_data():
    token, name = directory.bind_ticket()
    row = db.find_ticket(token)
    if row is None:
        abort(401, "This ticket link is invalid or expired. Please ask reception for help.")
    if name:
        row["organization"] = name
    return row


@bp.route("/api/ticket/push", methods=["GET", "PUT", "DELETE"])
def ticket_push():
    token, _ = directory.bind_ticket()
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


@bp.post("/api/staff/tickets/reset")
def reset_numbering():
    data = staff_data()
    state = data.get("numbering")
    if (data.get("confirm") is not True or not isinstance(state, dict)
            or set(state) != {"series", "next_number"}
            or any(type(value) is not int or value < 0 for value in state.values())):
        abort(400, "Invalid request.")
    return db.reset_numbering(state)


@bp.post("/api/staff/tickets")
def issue():
    category = staff_data().get("category")
    number, token = db.issue(category)
    if g.actor["org"] != directory.LOCAL:
        token = g.actor["org"] + "." + token
    origin = current_app.config.get("PUBLIC_ORIGIN") or request.host_url.rstrip("/")
    link = origin + url_for(".ticket", _anchor=token)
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
        return db.call_next(counter_id, staff_data().get("category"))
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
