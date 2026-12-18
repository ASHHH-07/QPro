"""Organization-owned profiles, branches and visitor check-in."""

import base64
import io
import math
import re
import secrets
import sqlite3
import time
from datetime import date, datetime
from datetime import time as clock
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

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
from PIL import Image, UnidentifiedImageError

from . import db
from . import directory as auth
from .accounts import field, identifier, invitation, invite, start_change

bp = Blueprint("workspace", __name__)


def entitlement(until):
    if until and until <= time.time():
        abort(409, "This plan has expired. Ask the organization administrator to renew.")


def check_open(prefs):
    if not prefs["self_service"]:
        abort(404)
    now = datetime.now(ZoneInfo(prefs["zone"]))
    if now.date().isoformat() in prefs["holidays"].split() or (
        prefs["opens"] and not prefs["opens"] <= now.strftime("%H:%M") < prefs["closes"]
    ):
        abort(409, "Online check-in is closed. Please contact reception.")


def owner():
    return g.actor["home"] == g.actor["org"] and not g.actor["parent"]


@bp.before_request
def authorize():
    if request.endpoint in ("workspace.join", "workspace.visitor_action"):
        return
    if not g.actor or g.actor["role"] != "admin":
        abort(403)
    auth.bind(g.actor["org"])


def image_data(previous):
    upload = request.files.get("logo")
    if not upload:
        return "" if field("clear_logo") else previous
    try:
        with Image.open(upload.stream, formats=["PNG", "JPEG"]) as image:
            if image.width * image.height > 4000000:
                abort(400, "Use a logo smaller than four megapixels.")
            image.thumbnail((120, 120))
            out = io.BytesIO()
            clean = image.convert("RGBA")
            clean.info.clear()
            clean.save(out, format="PNG")
        return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError):
        abort(400, "Use a valid PNG or JPEG logo.")


def save_settings():
    try:
        zone = field("zone")
        if not re.fullmatch(r"[A-Za-z0-9_+/-]{1,100}", zone):
            raise ValueError
        tz = ZoneInfo(zone)
        opens, closes = field("opens"), field("closes")
        if opens or closes:
            if (
                not re.fullmatch(r"[0-9]{2}:[0-9]{2}", opens)
                or not re.fullmatch(r"[0-9]{2}:[0-9]{2}", closes)
                or clock.fromisoformat(opens) >= clock.fromisoformat(closes)
            ):
                raise ValueError
        holidays = " ".join(
            sorted(
                {
                    date.fromisoformat(v).isoformat()
                    for v in field("holidays").replace(",", " ").split()
                }
            )
        )
        title = db.clean_label(field("title"))
        prefix = field("prefix").upper()
        message = field("announcement")
        days = int(field("retention") or 0)
        theme = field("theme")
        if (
            not re.fullmatch("[A-Z0-9-]{0,6}", prefix)
            or len(message) > 120
            or theme not in ("jade", "ocean", "plum")
            or days not in (0, 30, 90, 365)
        ):
            raise ValueError
    except (ValueError, ZoneInfoNotFoundError):
        abort(400, "Check the title, ticket prefix, time zone, opening hours and holiday dates.")
    logo = image_data(db.settings()["logo"])
    with db.get_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if (
            prefix != db.settings()["prefix"]
            and conn.execute("SELECT 1 FROM tickets WHERE status!='closed'").fetchone()
        ):
            abort(409, "Finish the active queue before changing the prefix.")
        conn.execute(
            """UPDATE preferences SET title=?,logo=?,prefix=?,announcement=?,zone=?,opens=?,closes=?,
                      holidays=?,self_service=?,automatic=?,retention=?,theme=?,
                      last_day=CASE WHEN automatic=0 OR zone<>? THEN ? ELSE last_day END""",
            (
                title,
                logo,
                prefix,
                message,
                zone,
                opens,
                closes,
                holidays,
                int(bool(field("self_service"))),
                int(bool(field("automatic"))),
                days,
                theme,
                zone,
                datetime.now(tz).date().isoformat(),
            ),
        )
        db.record(conn, "Updated profile and schedule")


@bp.route("/workspace", methods=["GET", "POST"])
def workspace():
    if request.method == "POST":
        save_settings()
        flash("Workspace saved. Refresh any open desks.")
        return redirect("/workspace", 303)
    prefs = db.settings()
    origin = current_app.config.get("PUBLIC_ORIGIN") or request.host_url.rstrip("/")
    link = origin + url_for(".join", slug=g.actor["code"])
    branches = (
        auth.directory()
        .execute(
            "SELECT code,name FROM organizations WHERE parent=? ORDER BY name", (g.actor["home"],)
        )
        .fetchall()
    )
    return render_template(
        "workspace.html",
        prefs=prefs,
        branches=branches,
        link=link,
        qr=segno.make_qr(link).png_data_uri(scale=4),
        owner=owner(),
    )


@bp.post("/branch")
def branch():
    if not owner():
        abort(403)
    entitlement(g.actor["valid_until"])
    slug = identifier("code")
    try:
        name = db.clean_label(field("name"))
    except ValueError as exc:
        abort(400, str(exc))
    new = secrets.token_hex(16)
    with start_change() as conn:
        limit = conn.execute(
            "SELECT branches FROM plans WHERE name=?", (g.actor["tier"],)
        ).fetchone()[0]
        if (
            conn.execute(
                "SELECT count(*) FROM organizations WHERE parent=?", (g.actor["org"],)
            ).fetchone()[0]
            >= limit
        ):
            abort(409, "Branch limit reached.")
        try:
            conn.execute(
                "INSERT INTO organizations(id,name,code,parent) VALUES(?,?,?,?)",
                (new, name, slug, g.actor["org"]),
            )
        except sqlite3.IntegrityError:
            abort(409, "This organization code is taken.")
        auth.disable_public_board(conn)
        db.prepare_queue(auth.queue_path(new), new, create=True)
        code = invite(conn, new, "admin", "admin")
        auth.audit("Added branch", slug)
    return invitation(code, "admin", slug)


@bp.post("/switch")
def switch():
    with start_change() as conn:
        slug = field("branch")
        target = None
        if slug:
            row = conn.execute(
                "SELECT id FROM enabled_orgs WHERE parent=? AND code=?", (g.actor["home"], slug)
            ).fetchone()
            if not row:
                abort(404)
            target = row[0]
            if field("action") == "invite":
                code = invite(conn, target, "admin", "admin", replace=True)
                auth.audit("Reissued branch invitation", slug)
                return invitation(code, "admin", slug)
        conn.execute(
            "UPDATE sessions SET branch=? WHERE digest=?", (target, auth.digest(session["sid"]))
        )
        auth.audit("Switched workspace", slug or "Home")
        auth.rotate_session(conn)
    return redirect("/staff", 303)


@bp.route("/join/<slug>", methods=["GET", "POST"])
def join(slug):
    org = (
        auth.directory()
        .execute(
            "SELECT id,name,valid_until FROM enabled_orgs WHERE code=? AND id!='platform'", (slug,)
        )
        .fetchone()
    )
    if not org:
        abort(404)
    auth.bind(org["id"])
    prefs = db.settings()
    check_open(prefs)
    entitlement(org["valid_until"])
    session.setdefault("csrf", secrets.token_urlsafe())
    if request.method == "POST":
        auth.throttle(auth.digest(f"check-in/{slug}/{request.remote_addr}"), limit=120)
        auth.throttle(auth.digest(f"join/{slug}/{session['csrf']}"))
        if (
            session.get("join_org") != org["id"]
            or session.get("join_time", 0) < time.time() - 900
            or not session.get("join_nonce")
            or field("nonce") != session.pop("join_nonce")
        ):
            abort(409, "Reopen the check-in page before requesting another ticket.")
        _, token = db.issue(field("category"), public=True, nonce=field("nonce"))
        if org["id"] != auth.LOCAL:
            token = org["id"] + "." + token
        return redirect(url_for("main.ticket", _anchor=token), 303)
    session.update(
        join_nonce=secrets.token_urlsafe(), join_org=org["id"], join_time=int(time.time())
    )
    categories = (
        db.get_db()
        .execute("SELECT DISTINCT category FROM counters WHERE slot IS NOT NULL ORDER BY category")
        .fetchall()
    )
    return render_template(
        "join.html", name=prefs["title"] or org["name"], prefs=prefs, categories=categories
    )


def details(token, result, name):
    conn = db.get_db()
    row = conn.execute(
        """SELECT t.id,t.category,s.priority,s.outcome,s.rating FROM tickets t JOIN service s
                      ON t.id=s.ticket WHERE token_hash=?""",
        (db.token_hash(token),),
    ).fetchone()
    if not row:
        abort(401)
    prefs = db.settings()
    result.update(
        organization=prefs["title"] or name or "",
        prefix=prefs["prefix"],
        logo=prefs["logo"],
        rating=row["rating"],
        can_rate=row["outcome"] == "served" and row["rating"] is None,
    )
    if row["outcome"] in ("missed", "cancelled"):
        result["status"] = row["outcome"]
    if result["status"] == "waiting":
        ahead = conn.execute(
            """SELECT count(*) FROM tickets t JOIN service s ON t.id=s.ticket
             WHERE status='waiting' AND category=? AND (priority>? OR (priority=? AND t.id<?))""",
            (row["category"], row["priority"], row["priority"], row["id"]),
        ).fetchone()[0]
        counters, busy = conn.execute(
            """SELECT count(*),count(a.id) FROM counters c LEFT JOIN calls a
                        ON a.counter_id=c.id AND a.closed_at IS NULL WHERE c.category=? AND slot IS NOT NULL""",
            (row["category"],),
        ).fetchone()
        average = conn.execute(
            """SELECT avg(duration) FROM (SELECT closed_at-called_at AS duration
           FROM calls a JOIN tickets t ON t.id=a.ticket_id JOIN service s ON s.ticket=t.id
           WHERE closed_at>called_at AND t.category=? AND s.outcome='served' ORDER BY a.id DESC LIMIT 30)""",
            (row["category"],),
        ).fetchone()[0]
        result.update(
            ahead=ahead,
            minutes=math.ceil(average * ((ahead + busy) // max(counters, 1)) / 60)
            if average
            else None,
        )


@bp.put("/api/ticket/action")
def visitor_action():
    token, _ = auth.bind_ticket()
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400)
    with db.get_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT id,status FROM tickets WHERE token_hash=? AND expires_at>unixepoch()",
            (db.token_hash(token),),
        ).fetchone()
        if not row:
            abort(401)
        uid = row["id"]
        if data == {"action": "cancel"} and row["status"] == "waiting":
            conn.execute(
                "UPDATE tickets SET status='closed',updated_at=unixepoch() WHERE id=?", (uid,)
            )
            conn.execute("UPDATE service SET outcome='cancelled' WHERE ticket=?", (uid,))
            conn.execute("DELETE FROM push_subscriptions WHERE ticket_id=?", (uid,))
            db.record(conn, "Cancelled", uid, "Visitor")
        elif type(data.get("rating")) is int and 1 <= data["rating"] <= 5:
            if not conn.execute(
                "UPDATE service SET rating=? WHERE ticket=? AND outcome='served' AND rating IS NULL",
                (data["rating"], uid),
            ).rowcount:
                abort(409)
            db.record(conn, "Rated service", uid, "Visitor")
        else:
            abort(409)
    return "", 204
