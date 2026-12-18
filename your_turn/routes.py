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
    if request.endpoint == "business.webhook":
        g.actor = None
        request.max_content_length = 262144
        return
    g.actor = directory.actor()
    if request.endpoint == "workspace.workspace":
        request.max_content_length = 512 * 1024
    if request.blueprint == "main":
        public = {
            "main.index",
            "main.login",
            "main.board",
            "main.announcements",
            "main.board_data",
            "main.display",
            "main.display_data",
            "main.ticket",
            "main.ticket_data",
            "main.ticket_push",
            "main.ticket_worker",
        }
        if request.endpoint not in public:
            if not g.actor:
                if request.endpoint == "main.staff":
                    return redirect(url_for(".login"))
                abort(401, "Please sign in again.")
            if request.endpoint != "main.logout":
                if g.actor["role"] not in ("admin", "staff"):
                    abort(403)
                permission = {
                    "main.manage_counter": "manage",
                    "main.reset_numbering": "reset",
                    "main.reset_queue": "reset",
                    "main.service_action": "serve",
                    "main.issue": "issue",
                    "main.call_next": "serve",
                    "main.close": "serve",
                }.get(request.endpoint)
                if (
                    permission
                    and g.actor["role"] == "staff"
                    and permission not in g.actor["permissions"].split(",")
                ):
                    abort(403)
                directory.bind(g.actor["org"])
                # A different organization may have signed in from a second tab.
                tab = request.headers.get("X-Desk-Session")
                if request.headers.get("X-Desk-User", g.actor["username"]) != g.actor["username"]:
                    abort(401)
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
    if request.blueprint in {"accounts", "security", "workspace", "business"}:
        return render_template("problem.html", message=error.description), error.code
    return error


@bp.app_errorhandler(db.QueueConflict)
def queue_conflict(error):
    if request.blueprint == "workspace" and not request.path.startswith("/api/"):
        return render_template("problem.html", message=str(error)), 409
    return {"error": str(error)}, 409


@bp.app_errorhandler(sqlite3.DatabaseError)
def database_unavailable(error):
    current_app.logger.error("Queue database unavailable (%s).", type(error).__name__)
    if request.endpoint == "business.health":
        return {"status": "unavailable"}, 503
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
    return render_template(
        "staff.html",
        prefs=db.settings(),
        display_link=url_for(".display", _anchor=display),
        **db.queue(),
    )


@bp.get("/announcements")
def announcements():
    return render_template("announcements.html")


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
    prefs = db.settings()
    return {
        "calls": snapshot["calls"],
        "repeats": snapshot["repeats"],
        "announcement": prefs["announcement"],
        "prefix": prefs["prefix"],
        "theme": prefs["theme"],
        "logo": prefs["logo"],
        "organization": prefs["title"] or name,
    }, {"X-Ticket-Series": str(snapshot["series"])}


@bp.get("/ticket/<clinic>")
@bp.get("/ticket")
def ticket(clinic=None):
    return render_template("ticket.html", legacy_org=directory.legacy_org(clinic) if clinic else "")


@bp.get("/ticket-worker.js")
def ticket_worker():
    return current_app.send_static_file("ticket-worker.js")


@bp.get("/api/board")
def board_data():
    directory.public_board()
    snapshot = db.board()
    result = {"calls": snapshot["calls"]}
    if request.headers.get("X-Display-Details") == "1":
        result.update(repeats=snapshot["repeats"], prefix=db.settings()["prefix"])
    return result, {"X-Ticket-Series": str(snapshot["series"])}


@bp.get("/api/ticket/<clinic>")
@bp.get("/api/ticket")
def ticket_data(clinic=None):
    token, name = directory.bind_ticket()
    row = db.find_ticket(token)
    if row is None:
        abort(401, "This ticket link is invalid or expired. Please ask reception for help.")
    if name:
        row["organization"] = name
    if request.headers.get("X-Ticket-Details") == "1":
        from .workspace import details

        details(token, row, name)
    return row


@bp.route("/api/ticket/<clinic>/push", methods=["GET", "PUT", "DELETE"])
@bp.route("/api/ticket/push", methods=["GET", "PUT", "DELETE"])
def ticket_push(clinic=None):
    token, _ = directory.bind_ticket()
    if request.method in ("GET", "HEAD"):
        return push.settings(token, request.headers.get("X-Subscription-ID"))
    body = request.get_json(silent=True)
    push.update(
        token,
        body,
        remove=request.method == "DELETE",
        existing_only=request.if_match.star_tag,
    )
    return "", 204


@bp.get("/api/staff/queue")
def staff_queue():
    return db.queue()


@bp.post("/api/staff/queue/reset")
def reset_queue():
    data = staff_data()
    revision = data.get("revision")
    if data.get("confirm") is not True or type(revision) is not int or not 0 <= revision < 2**63:
        abort(400, "Invalid request.")
    db.reset_queue(revision)
    return "", 204


@bp.post("/api/staff/tickets/reset")
def reset_numbering():
    data = staff_data()
    state = data.get("numbering")
    if (
        data.get("confirm") is not True
        or not isinstance(state, dict)
        or set(state) != {"series", "next_number"}
        or any(type(value) is not int or value < 0 for value in state.values())
    ):
        abort(400, "Invalid request.")
    return db.reset_numbering(state)


@bp.post("/api/staff/tickets")
def issue():
    from .workspace import entitlement

    entitlement(g.actor["valid_until"])
    data = staff_data()
    category = data.get("category")
    number, token = db.issue(
        category, priority=data.get("priority") is True, expected_run=data.get("run")
    )
    if g.actor["org"] != directory.LOCAL:
        token = g.actor["org"] + "." + token
    origin = current_app.config.get("PUBLIC_ORIGIN") or request.host_url.rstrip("/")
    link = origin + url_for(".ticket", _anchor=token)
    # Keep the bearer link inside the no-store response. No QR service or URL logs.
    return {
        "number": number,
        "prefix": db.settings()["prefix"],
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


@bp.post("/api/staff/tickets/<int:ticket_id>/<any(recall,missed,restore):action>")
def service_action(ticket_id, action):
    validate_id(ticket_id)
    if action == "missed":
        try:
            db.close_ticket(ticket_id, missed=True)
        except LookupError:
            abort(404)
        return "", 204
    with db.get_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if action == "recall":
            changed = conn.execute(
                """UPDATE service SET repeats=repeats+1 WHERE ticket=?
                      AND EXISTS(SELECT 1 FROM tickets WHERE id=? AND status='called')""",
                (ticket_id, ticket_id),
            )
        else:
            changed = conn.execute(
                """UPDATE service SET outcome=NULL,repeats=repeats+1,operator=NULL,desk=NULL
                WHERE ticket=? AND outcome='missed' AND EXISTS(
                SELECT 1 FROM tickets t JOIN counters c ON c.category=t.category AND c.slot IS NOT NULL
                WHERE t.id=? AND t.series=(SELECT series FROM ticket_numbering))""",
                (ticket_id, ticket_id),
            )
            if changed.rowcount:
                conn.execute("DELETE FROM calls WHERE ticket_id=?", (ticket_id,))
                conn.execute(
                    "UPDATE tickets SET status='waiting',updated_at=unixepoch() WHERE id=?",
                    (ticket_id,),
                )
        if not changed.rowcount:
            abort(409, "Ticket changed or no matching counter is available.")
        db.record(conn, action, ticket_id)
    return "", 204
