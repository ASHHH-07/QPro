"""Business metadata only. Never open an operational queue from billing or support."""

import io
import os
import re
import secrets
import sqlite3
import time
from datetime import datetime, timezone

import stripe
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_file,
    session,
)
from reportlab.pdfgen.canvas import Canvas

from . import directory as auth
from .accounts import field, identifier, start_change

bp = Blueprint("business", __name__)


def utc(timestamp):
    return (
        datetime.fromtimestamp(timestamp, timezone.utc).strftime("%d %b %Y")
        if timestamp
        else "No expiry"
    )


def stripe_enabled():
    return bool(
        os.getenv("QPRO_STRIPE_KEY")
        and os.getenv("QPRO_STRIPE_WEBHOOK")
        and current_app.config.get("PUBLIC_ORIGIN")
    )


@bp.before_request
def access():
    if request.endpoint in (
        "business.register",
        "business.webhook",
        "business.policies",
        "business.health",
    ):
        return
    if not g.actor:
        abort(401)
    if request.endpoint in (
        "business.business",
        "business.plans",
        "business.decline",
        "business.issue_invoice",
        "business.reply",
        "business.settle",
    ):
        if g.actor["role"] != "super":
            abort(403)
    elif not (request.endpoint == "business.invoice" and g.actor["role"] == "super"):
        if g.actor["role"] != "admin" or g.actor["parent"]:
            abort(403)


@bp.route("/register", methods=["GET", "POST"])
def register():
    session.setdefault("csrf", secrets.token_urlsafe())
    if request.method == "POST":
        auth.throttle(auth.digest("registration/" + str(request.remote_addr)))
        code = identifier("code")
        name = field("name")
        email = field("contact")
        if (
            not name.isprintable()
            or not 1 <= len(name) <= 32
            or not re.fullmatch(r"[^@\s]{1,64}@[^@\s]{1,180}\.[A-Za-z]{2,24}", email)
        ):
            abort(400, "Check the organization name and business email.")
        with auth.directory() as conn:
            conn.execute(
                """INSERT OR IGNORE INTO registrations(name,code,contact)
              SELECT ?,?,? WHERE NOT EXISTS(SELECT 1 FROM organizations WHERE code=?)""",
                (name, code, email, code),
            )
        flash(
            "Request received. The platform team reviews new organizations before issuing access."
        )
        return redirect("/login", 303)
    return render_template("register.html")


def listing(platform=False):
    conn = auth.directory()
    clause = "" if platform else " WHERE o.id=?"
    args = () if platform else (g.actor["org"],)
    invoices = conn.execute(
        "SELECT i.*,o.code FROM invoices i JOIN organizations o ON o.id=i.org"
        + clause
        + " ORDER BY i.created DESC",
        args,
    ).fetchall()
    support = conn.execute(
        "SELECT s.*,o.code FROM support s JOIN organizations o ON o.id=s.org"
        + clause
        + " ORDER BY s.id DESC",
        args,
    ).fetchall()
    return dict(
        utc=utc,
        invoices=invoices,
        support=support,
        plans=conn.execute("SELECT * FROM plans ORDER BY rowid").fetchall(),
        can_pay=stripe_enabled(),
    )


@bp.get("/business")
def business():
    conn = auth.directory()
    orgs = conn.execute(
        "SELECT * FROM organizations WHERE parent IS NULL AND id<>'platform' ORDER BY name"
    ).fetchall()
    totals = conn.execute("""SELECT coalesce(sum(amount),0),coalesce(sum(CASE WHEN paid>=unixepoch()-2592000 THEN amount ELSE 0 END),0)
                   FROM invoices WHERE paid IS NOT NULL""").fetchone()
    return render_template(
        "business.html",
        **listing(True),
        orgs=orgs,
        totals=totals,
        registrations=conn.execute("SELECT * FROM registrations ORDER BY created").fetchall(),
        active=sum(o["active"] and (o["until"] is None or o["until"] > time.time()) for o in orgs),
    )


@bp.post("/business/decline")
def decline():
    with start_change() as conn:
        conn.execute("DELETE FROM registrations WHERE code=?", (field("code"),))
        auth.audit("Declined registration", field("code"))
    return redirect("/business", 303)


@bp.post("/business/plans")
def plans():
    try:
        seats, branches, price, days = [
            int(field(k)) for k in ("seats", "branches", "price", "days")
        ]
        if not (
            1 <= seats <= 10000
            and 0 <= branches <= 500
            and 0 <= price <= 999999
            and 1 <= days <= 366
        ):
            raise ValueError
    except ValueError:
        abort(400, "Check plan limits, price and duration.")
    name = field("plan")
    if name not in auth.PLANS or (name == "Trial" and price):
        abort(400)
    with start_change() as conn:
        conn.execute(
            "UPDATE plans SET seats=?,branches=?,price=?,days=? WHERE name=?",
            (seats, branches, price, days, name),
        )
        auth.audit("Updated plan", name)
    flash("Plan saved. Existing invoices and expiry dates are unchanged.")
    return redirect("/business", 303)


@bp.post("/business/invoice")
def issue_invoice():
    with start_change() as conn:
        org = conn.execute(
            "SELECT id FROM organizations WHERE code=? AND parent IS NULL AND id!='platform'",
            (field("code"),),
        ).fetchone()
        plan = conn.execute("SELECT * FROM plans WHERE name=?", (field("plan"),)).fetchone()
        if not org or not plan:
            abort(400)
        if plan["name"] == "Trial":
            conn.execute(
                "UPDATE organizations SET plan='Trial',until=max(coalesce(until,0),unixepoch())+? WHERE id=?",
                (plan["days"] * 86400, org["id"]),
            )
            auth.audit("Granted trial", field("code"))
        else:
            if not plan["price"]:
                abort(400, "Configure a plan price before invoicing.")
            try:
                conn.execute(
                    "INSERT INTO invoices(id,org,plan,amount,days) VALUES(?,?,?,?,?)",
                    (secrets.token_hex(10), org["id"], plan["name"], plan["price"], plan["days"]),
                )
            except sqlite3.IntegrityError:
                abort(409, "An unpaid invoice already exists.")
            auth.audit("Issued invoice", field("code"))
    flash("Subscription record updated.")
    return redirect("/business", 303)


def get_invoice(uid):
    row = (
        auth.directory()
        .execute(
            """SELECT i.*,o.name,o.code FROM invoices i JOIN organizations o ON i.org=o.id
                    WHERE i.id=?""",
            (uid,),
        )
        .fetchone()
    )
    if not row or (g.actor["role"] != "super" and row["org"] != g.actor["org"]):
        abort(404)
    return row


@bp.get("/invoices/<uid>")
def invoice(uid):
    row = get_invoice(uid)
    out = io.BytesIO()
    doc = Canvas(out)
    doc.setFont("Helvetica-Bold", 24)
    doc.drawString(50, 760, "QPro   /   Service invoice")
    doc.setFont("Helvetica", 13)
    for idx, line in enumerate(
        [
            f"Invoice {uid}",
            utc(row["created"]),
            row["name"] + " (" + row["code"] + ")",
            f"{row['plan']} membership for {row['days']} days",
            f"Total INR {row['amount']:,}",
            "Paid " + utc(row["paid"]) if row["paid"] else "Awaiting payment",
        ]
    ):
        doc.drawString(50, 700 - idx * 34, line)
    doc.save()
    out.seek(0)
    return send_file(out, download_name=f"QPro-{uid}.pdf", as_attachment=True)


def credit(conn, row, reference, actor):
    try:
        changed = conn.execute(
            "UPDATE invoices SET paid=unixepoch(),reference=? WHERE id=? AND paid IS NULL",
            (reference, row["id"]),
        )
    except sqlite3.IntegrityError:
        abort(409, "This transaction is already recorded.")
    if changed.rowcount:
        conn.execute(
            "UPDATE organizations SET plan=?,until=max(coalesce(until,0),unixepoch())+? WHERE id=?",
            (row["plan"], row["days"] * 86400, row["org"]),
        )
        auth.audit("Payment recorded", row["id"], org="platform", username=actor)


@bp.post("/business/settle/<uid>")
def settle(uid):
    with start_change() as conn:
        row = get_invoice(uid)
        if row["paid"] or row["checkout"]:
            abort(409, "This invoice is already settled or in checkout.")
        if field("confirm") != row["code"]:
            abort(400, "Check the organization code.")
        if field("action") == "void":
            conn.execute("DELETE FROM invoices WHERE id=?", (uid,))
            auth.audit("Voided unpaid invoice", uid)
        else:
            if (
                not re.fullmatch("[A-Za-z0-9_-]{6,64}", field("reference"))
                or field("confirm") != row["code"]
            ):
                abort(400, "Enter the verified transaction reference and organization code.")
            credit(conn, row, "offline/" + field("reference"), g.actor["username"])
    return redirect("/business", 303)


@bp.post("/billing/checkout/<uid>")
def checkout(uid):
    row = get_invoice(uid)
    if not stripe_enabled() or row["paid"]:
        abort(409, "Checkout is unavailable.")
    origin = current_app.config["PUBLIC_ORIGIN"]
    try:
        params = {"api_key": os.environ["QPRO_STRIPE_KEY"]}
        if row["checkout"]:
            obj = stripe.checkout.Session.retrieve(row["checkout"], **params)
        else:
            obj = stripe.checkout.Session.create(
                **params,
                mode="payment",
                client_reference_id=uid,
                idempotency_key=f"qpro-{uid}-{row['attempt']}",
                success_url=origin + "/billing",
                cancel_url=origin + "/billing",
                line_items=[
                    {
                        "price_data": {
                            "currency": "inr",
                            "unit_amount": row["amount"] * 100,
                            "product_data": {"name": "QPro " + row["plan"]},
                        },
                        "quantity": 1,
                    }
                ],
            )
    except stripe.StripeError:
        abort(503, "Payment provider unavailable.")
    if not obj.url:
        abort(409, "Checkout closed. Await payment confirmation or request a new invoice.")
    with start_change() as conn:
        if not conn.execute(
            "UPDATE invoices SET checkout=? WHERE id=? AND paid IS NULL AND attempt=? AND (checkout IS NULL OR checkout=?)",
            (obj.id, uid, row["attempt"], obj.id),
        ).rowcount:
            abort(409)
    return render_template("checkout.html", link=obj.url)


@bp.post("/stripe/events")
def webhook():
    if not stripe_enabled():
        abort(404)
    try:
        event = stripe.Webhook.construct_event(
            request.get_data(),
            request.headers.get("Stripe-Signature", ""),
            os.environ["QPRO_STRIPE_WEBHOOK"],
        )
        kind = event["type"]
        if not isinstance(kind, str):
            abort(400)
    except (ValueError, KeyError, TypeError, AttributeError, stripe.SignatureVerificationError):
        abort(400)
    if kind in (
        "checkout.session.completed",
        "checkout.session.async_payment_succeeded",
        "checkout.session.expired",
        "checkout.session.async_payment_failed",
    ):
        try:
            obj = event["data"]["object"]
            checkout_id = obj["id"]
            if not isinstance(checkout_id, str) or not checkout_id:
                abort(400)
            failed = kind in ("checkout.session.expired", "checkout.session.async_payment_failed")
            if not failed:
                paid = obj["payment_status"] == "paid"
                if paid:
                    amount = obj["amount_total"]
                    currency = obj["currency"]
                    reference = obj["client_reference_id"]
        except (KeyError, TypeError, AttributeError):
            abort(400)
        with auth.directory() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM invoices WHERE checkout=?", (checkout_id,)).fetchone()
            if row and not row["paid"]:
                if failed:
                    conn.execute(
                        "UPDATE invoices SET checkout=NULL,attempt=attempt+1 WHERE id=?",
                        (row["id"],),
                    )
                elif paid:
                    if (
                        type(amount) is not int
                        or amount != row["amount"] * 100
                        or currency != "inr"
                        or reference != row["id"]
                    ):
                        abort(400)
                    credit(conn, row, "stripe/" + checkout_id, "Stripe")
    return "", 204


def message():
    value = " ".join(field("message").split())
    if not 5 <= len(value) <= 500:
        abort(400, "Enter a message of 5–500 characters.")
    return value


@bp.route("/billing", methods=["GET", "POST"])
def billing():
    if request.method == "POST":
        with start_change() as conn:
            conn.execute(
                "INSERT INTO support(org,message) VALUES(?,?)", (g.actor["org"], message())
            )
            auth.audit("Opened support request", "Business support")
        return redirect("/billing", 303)
    return render_template("billing.html", **listing())


@bp.post("/business/reply")
def reply():
    with start_change() as conn:
        if not field("id").isascii() or not field("id").isdigit():
            abort(400)
        if not conn.execute(
            "UPDATE support SET reply=? WHERE id=? AND reply IS NULL", (message(), field("id"))
        ).rowcount:
            abort(409)
        auth.audit("Replied to support request", field("id"))
    return redirect("/business", 303)


@bp.get("/policies")
def policies():
    return render_template("policies.html")


@bp.get("/health")
def health():
    conn = auth.directory()
    if not conn.execute("SELECT 1 FROM organizations WHERE id='platform'").fetchone():
        return {"status": "unavailable"}, 503
    from .maintenance import check_storage

    check_storage()
    last = conn.execute("SELECT maintenance,heartbeat FROM worker_status WHERE id=1").fetchone()
    now = time.time()
    recent = bool(last and last[0] and 0 <= now - last[0] < 4200)
    live = bool(last and last[1] and 0 <= now - last[1] < 120)
    ready = (recent and live) or not current_app.config.get("PUBLIC_ORIGIN")
    return {
        "status": "ok" if ready else "degraded",
        "maintenance": "recent" if recent else "check worker",
        "worker": "recent" if live else "check worker",
    }, 200 if ready else 503
