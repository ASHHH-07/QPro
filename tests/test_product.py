import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from unittest.mock import patch
from urllib.parse import urlsplit

import pyotp
from cryptography.exceptions import InvalidTag
from openpyxl import load_workbook

from your_turn import db, directory, maintenance

from .test_organizations import OrganizationCase, bearer
from .test_queue import CALL, CLOSE, ISSUE, QUEUE


class ProductTests(OrganizationCase):
    def test_security_recovery_and_replay(self):
        user = self.create("cobalt")
        page = self.form(user, "/security", current=self.password, action="enroll")
        seed = re.search("<p>([A-Z2-7]{32})</p>", page.text)[1]
        otp = pyotp.TOTP(seed)
        code = otp.now()
        page = self.form(user, "/security", current=self.password, action="confirm", otp=code)
        key = re.search('id="recovery" readonly value="([\\w-]+)"', page.text)[1]
        who = self.app.test_client()
        who.get("/login")
        args = dict(organization="cobalt", username="admin", password=self.password)
        self.assertEqual(self.form(who, "/login", **args).status_code, 401)
        self.assertEqual(self.form(who, "/login", **args, otp=code).status_code, 401)
        with patch("your_turn.security.time.time", return_value=time.time() + 30):
            valid = otp.at(time.time())
            self.assertEqual(self.form(who, "/login", **args, otp=valid).status_code, 303)
        other = self.app.test_client()
        other.get("/recover")
        fresh = secrets.token_urlsafe()
        recovery = dict(
            organization="cobalt", username="admin", password=fresh, confirm=fresh, recovery=key
        )
        self.assertEqual(self.form(other, "/recover", **recovery).status_code, 303)
        self.assertEqual(user.get(QUEUE).status_code, 401)
        self.assertEqual(who.get(QUEUE).status_code, 401)
        other.get("/recover")
        self.assertEqual(self.form(other, "/recover", **recovery).status_code, 400)
        self.login("cobalt", password=fresh)

    def test_branch_rights_and_suspension(self):
        a, b = self.create("north"), self.create("south")
        code = self.invite_code(self.form(a, "/branch", code="hill", name="Hill"))
        self.activate(code)
        branch = self.login("hill")
        self.assertEqual(self.issue_for(branch)[0], 1)
        self.assertEqual(self.form(b, "/switch", branch="hill").status_code, 404)
        self.assertNotIn("hill", self.root.get("/platform").text)
        old = self.csrf(a)
        self.assertEqual(self.form(a, "/switch", branch="hill").status_code, 303)
        self.assertEqual(a.post(ISSUE, headers=old).status_code, 403)
        self.assertEqual(self.issue_for(a)[0], 2)
        self.form(a, "/switch", branch="")
        self.assertEqual(self.issue_for(a)[0], 1)
        self.assertEqual(self.form(a, "/branch", code="mountain", name="Mountain").status_code, 409)
        code = self.invite_code(self.form(a, "/team", username="manager", role="admin"))
        self.activate(code)
        manager = self.login("north", "manager")
        self.assertEqual(manager.get("/team").status_code, 200)
        self.assertEqual(
            self.form(manager, "/team", username="newadmin", role="admin").status_code, 403
        )
        code = self.invite_code(
            self.form(
                manager, "/team", username="assistant", role="staff", controls="1", grant="issue"
            )
        )
        self.activate(code)
        staff = self.login("north", "assistant")
        self.issue_for(staff)
        for path in (CALL.format(1), "/api/staff/counters", ISSUE + "/reset", QUEUE + "/reset"):
            self.assertEqual(self.form(staff, path).status_code, 403)
        for path in ("/business", "/reports", "/workspace", "/billing"):
            self.assertEqual(staff.get(path).status_code, 403)
        self.form(self.root, "/platform/north", action="suspend", confirm="north")
        self.assertEqual(branch.get(QUEUE).status_code, 401)
        self.assertEqual(manager.get(QUEUE).status_code, 401)
        self.assertEqual(b.get(QUEUE).status_code, 200)

    def test_public_priority_missed_rating_and_reports(self):
        a = self.create("lake")
        visitor = self.app.test_client()
        self.assertEqual(visitor.get("/join/lake").status_code, 404)
        settings = dict(
            title="Lakeside",
            zone="Asia/Kolkata",
            prefix="L-",
            theme="jade",
            self_service="on",
            automatic="on",
        )
        self.assertEqual(self.form(a, "/workspace", **settings).status_code, 303)
        self.assertIn("Lakeside", visitor.get("/join/lake").text)
        with visitor.session_transaction() as s:
            nonce = s["join_nonce"]
        result = self.form(visitor, "/join/lake", nonce=nonce, category="Normal")
        self.assertEqual(result.status_code, 303)
        self.assertEqual(
            self.form(visitor, "/join/lake", nonce=nonce, category="Normal").status_code, 409
        )
        token = urlsplit(result.location).fragment
        headers = {**bearer(token), "X-Ticket-Details": "1"}

        def detail():
            return visitor.get("/api/ticket", headers=headers).json

        self.assertEqual(detail()["prefix"], "L-")
        a.post(ISSUE, headers=self.csrf(a), json={"priority": True})
        self.assertEqual(detail()["ahead"], 1)
        self.assertEqual(self.form(a, CALL.format(1)).json["number"], 2)
        self.form(a, CLOSE.format(2))
        self.assertEqual(self.form(a, CALL.format(1)).json["number"], 1)
        for action in ("recall", "missed", "restore"):
            self.assertEqual(self.form(a, f"{ISSUE}/1/{action}").status_code, 204)
        self.assertEqual(detail()["status"], "waiting")
        self.form(a, CALL.format(2))
        self.form(a, CLOSE.format(1))
        for status in (204, 409):
            self.assertEqual(
                visitor.put("/api/ticket/action", headers=headers, json={"rating": 5}).status_code,
                status,
            )
        _, cancel = self.issue_for(a)
        self.assertEqual(
            visitor.put(
                "/api/ticket/action", headers=bearer(cancel), json={"action": "cancel"}
            ).status_code,
            204,
        )
        self.assertIn("cancelled", a.get("/reports").text)
        self.assertEqual(self.root.get("/reports").status_code, 403)
        pdf = a.get("/reports?format=pdf")
        self.assertTrue(pdf.data.startswith(b"%PDF"))
        book = load_workbook(io.BytesIO(a.get("/reports?format=xlsx").data))
        self.assertEqual(book["Visits"].max_row, 4)
        self.assertEqual(book["Overview"]["C2"].value, 2)
        self.assertEqual(book["Overview"]["F2"].value, 5)
        self.assertEqual(
            self.form(a, "/workspace", **settings, holidays="not-a-date").status_code, 400
        )

    def test_encrypted_restore_and_retention(self):
        admin = self.create("clinic")
        self.issue_for(admin)
        self.issue()
        self.post(CALL.format(1))
        self.post(CLOSE.format(1))
        path = self.settings["DATABASE"].parent
        with (
            self.app.app_context(),
            patch.dict(
                os.environ,
                {
                    "QPRO_BACKUP_PASSPHRASE": secrets.token_hex(26),
                    "QPRO_BACKUP_DIR": str(path / "private"),
                },
            ),
        ):
            with db.get_db() as conn:
                conn.execute("UPDATE preferences SET retention=30")
                conn.execute("UPDATE tickets SET expires_at=1,updated_at=1")
            maintenance.maintain()
            self.assertEqual(db.get_db().execute("SELECT count(*) FROM tickets").fetchone()[0], 0)
            source = next((path / "private").glob("*.qpro"))
            self.assertNotIn(b"SQLite format", source.read_bytes())
            maintenance.restore(source, path / "restored")
            with closing(sqlite3.connect(path / "restored/test.sqlite3")) as restored:
                self.assertEqual(restored.execute("SELECT count(*) FROM tickets").fetchone()[0], 1)
            with closing(sqlite3.connect(path / "restored/test.directory.sqlite3")) as restored:
                self.assertEqual(restored.execute("SELECT count(*) FROM sessions").fetchone()[0], 0)
            tampered = path / "bad"
            tampered.write_bytes(source.read_bytes()[:-1])
            with self.assertRaises(InvalidTag):
                maintenance.restore(tampered, path / "unsafe")

    def test_invoice_scope_signed_events_and_support(self):
        a, b = self.create("first"), self.create("second")
        request = self.app.test_client()
        request.get("/register")
        self.assertEqual(
            self.form(
                request, "/register", name="New", code="new", contact="user@example.org"
            ).status_code,
            303,
        )
        self.assertIn("user@example.org", self.root.get("/business").text)
        self.assertEqual(self.form(a, "/billing", message="Please renew").status_code, 303)
        self.assertNotIn("Please renew", b.get("/billing").text)
        self.form(self.root, "/business/reply", id=1, message="Confirmed")
        self.assertIn("Confirmed", a.get("/billing").text)
        self.form(
            self.root, "/business/plans", plan="Standard", price=800, seats=6, branches=2, days=30
        )
        self.assertEqual(
            self.form(self.root, "/business/invoice", plan="Standard", code="first").status_code,
            303,
        )
        with self.app.app_context(), directory.directory() as conn:
            uid = conn.execute("SELECT id FROM invoices").fetchone()[0]
            conn.execute("UPDATE invoices SET checkout='cs_test'")
        self.assertEqual(b.get("/invoices/" + uid).status_code, 404)
        self.assertTrue(a.get("/invoices/" + uid).data.startswith(b"%PDF"))
        self.assertEqual(self.form(a, "/business/settle/" + uid).status_code, 403)
        self.app.config["PUBLIC_ORIGIN"] = "https://example.org"
        event = {
            "id": "evt_123",
            "object": "event",
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": "cs_test",
                    "object": "checkout.session",
                    "payment_status": "paid",
                    "currency": "inr",
                    "amount_total": 80000,
                    "client_reference_id": uid,
                }
            },
        }
        payload = json.dumps(event)
        secret = secrets.token_hex()
        ts = int(time.time())
        signature = hmac.new(secret.encode(), f"{ts}.{payload}".encode(), "sha256").hexdigest()
        with patch.dict(os.environ, {"QPRO_STRIPE_KEY": "test", "QPRO_STRIPE_WEBHOOK": secret}):
            self.assertEqual(request.post("/stripe/events", data=payload).status_code, 400)
            for _ in range(2):
                self.assertEqual(
                    request.post(
                        "/stripe/events",
                        data=payload,
                        headers={"Stripe-Signature": f"t={ts},v1={signature}"},
                    ).status_code,
                    204,
                )
        with self.app.app_context():
            until = (
                directory.directory()
                .execute("SELECT until FROM organizations WHERE code='first'")
                .fetchone()[0]
            )
            self.assertAlmostEqual((until - time.time()) / 86400, 60, places=2)
        self.assertIn("Standard", a.get("/billing").text)

    def test_parallel_queues_and_auto_reset(self):
        a, b = self.create("red"), self.create("blue")
        with ThreadPoolExecutor(max_workers=8) as pool:

            def issue(i):
                client, headers = (a, ha) if i % 2 else (b, hb)
                result = client.post(ISSUE, headers=headers)
                self.assertEqual(result.status_code, 201)
                return result.json["number"]

            ha, hb = self.csrf(a), self.csrf(b)
            numbers = list(pool.map(issue, range(40)))
        for offset in (0, 1):
            self.assertEqual(sorted(numbers[offset::2]), list(range(1, 21)))
        with self.app.app_context(), db.get_db() as conn:
            conn.execute("UPDATE preferences SET automatic=1,last_day='2020-01-01'")
            conn.execute("UPDATE ticket_numbering SET next_number=10")
        self.assertEqual(self.issue_for(self.client)[0], 1)
