"""Exercise failure and recovery on disposable installations only."""

import os
import re
import secrets
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import patch

import click
import pyotp

from your_turn import create_app, db, directory, maintenance, release

from .test_organizations import OrganizationCase, bearer
from .test_queue import CALL, CLOSE, ISSUE, QUEUE


class ReliabilityTests(OrganizationCase):
    def test_old_cookie_cannot_follow_branch_switch_or_session_revocation(self):
        admin = self.create("central")
        self.invite_code(self.form(admin, "/branch", code="east", name="East"))
        cookie = self.app.config["SESSION_COOKIE_NAME"]
        for path, data in (
            ("/switch", {"branch": "east"}),
            ("/security", {"action": "revoke", "current": self.password}),
        ):
            old = admin.get_cookie(cookie).value
            headers = self.csrf(admin)
            self.assertEqual(self.form(admin, path, **data).status_code, 303)
            replay = self.app.test_client()
            replay.set_cookie(cookie, old)
            self.assertEqual(replay.get(QUEUE).status_code, 401)
            self.assertEqual(replay.post(ISSUE, headers=headers).status_code, 401)
            self.assertEqual(admin.get(QUEUE).status_code, 200)
        self.assertEqual(self.issue_for(admin)[0], 1)

    def test_authenticator_setup_session_expiry_and_password_change(self):
        admin = self.create("drift")
        other = self.login("drift")

        def enroll():
            page = self.form(admin, "/security", current=self.password, action="enroll")
            return pyotp.TOTP(re.search("<p>([A-Z2-7]{32})</p>", page.text)[1])

        def confirm(client, otp):
            return self.form(
                client, "/security", current=self.password, action="confirm", otp=otp.now()
            ).status_code

        otp = enroll()
        self.assertEqual(confirm(other, otp), 400)
        with patch("your_turn.security.time.time", return_value=time.time() + 605):
            self.assertEqual(confirm(admin, otp), 400)
        otp = enroll()
        self.assertEqual(confirm(admin, otp), 200)
        self.assertEqual(other.get(QUEUE).status_code, 401)
        self.assertIn('name="otp"', admin.get("/password").text)
        fresh = secrets.token_urlsafe(24)
        data = dict(current=self.password, password=fresh, confirm=fresh)
        self.assertEqual(self.form(admin, "/password", **data).status_code, 400)
        with patch("your_turn.security.time.time", return_value=time.time() + 30):
            self.assertEqual(self.form(admin, "/password", **data, otp=otp.now()).status_code, 303)
        self.assertEqual(admin.get(QUEUE).status_code, 401)
        self.login("drift", password=fresh, status=401)
        with self.app.app_context(), directory.directory() as conn:
            conn.execute("UPDATE accounts SET mfa=? WHERE mfa IS NOT NULL", (b"invalid",))
        anonymous = self.app.test_client()
        anonymous.get("/login")
        with self.assertLogs(self.app.logger, level="ERROR"):
            self.assertEqual(
                self.form(
                    anonymous,
                    "/login",
                    username="admin",
                    organization="drift",
                    password=fresh,
                    otp="123456",
                ).status_code,
                503,
            )

    def test_missing_files_never_replaced_on_request_or_restart(self):
        self.issue()
        base = self.settings["DATABASE"]
        for file in (base, base.with_suffix(".directory.sqlite3")):
            saved = file.with_suffix(".saved")
            file.rename(saved)
            try:
                with self.assertLogs(self.app.logger, level="ERROR"):
                    for path in (QUEUE, "/health"):
                        self.assertEqual(self.client.get(path).status_code, 503)
                with self.app.app_context(), self.assertRaises(RuntimeError):
                    db.ensure_schema()
                self.assertFalse(file.exists())
            finally:
                saved.rename(file)
        self.assertEqual(self.client.get(QUEUE).json["waiting"][0]["number"], 1)

    def test_mismatched_installations_cannot_open_or_back_up(self):
        base = self.settings["DATABASE"]
        other = base.with_name("other.sqlite3")
        with create_app({**self.settings, "DATABASE": other}).app_context():
            db.ensure_schema()
        base.write_bytes(other.read_bytes())
        with self.assertLogs(self.app.logger, level="ERROR"):
            self.assertEqual(self.client.get(QUEUE).status_code, 503)
            self.assertEqual(self.client.get("/health").status_code, 503)
        with self.app.app_context():
            with self.assertRaises(sqlite3.OperationalError):
                db.ensure_schema()
            with self.assertRaises(sqlite3.OperationalError):
                maintenance.snapshot(base.with_suffix(".qpro"))

    def test_restore_is_all_or_nothing_and_invalidates_display_links(self):
        admin = self.create("garden")
        display = self.display(admin)
        self.issue_for(admin)
        folder = self.settings["DATABASE"].parent
        archive = folder / "backup.qpro"
        target = folder / "restored"
        with self.app.app_context():
            maintenance.snapshot(archive)
            with patch.object(db, "verify_identity", side_effect=sqlite3.DatabaseError):
                with self.assertRaises(sqlite3.DatabaseError):
                    maintenance.restore(archive, target)
            self.assertFalse(target.exists())
            maintenance.restore(archive, target)
            with self.assertRaises(click.ClickException):
                maintenance.restore(archive, target)
        restored = create_app({**self.settings, "DATABASE": target / "test.sqlite3"})
        with restored.app_context():
            db.ensure_schema()
            self.assertFalse(directory.directory().execute("SELECT 1 FROM sessions").fetchone())
        self.assertEqual(
            restored.test_client().get("/api/display", headers=bearer(display)).status_code, 401
        )
        self.assertEqual(admin.get("/api/display", headers=bearer(display)).status_code, 200)

    def test_hosted_worker_health_and_release_upgrade(self):
        path = self.settings["DATABASE"].parent / "hosted"
        origin = "https://example.org"
        env = {
            "YOUR_TURN_DATA_DIR": str(path),
            "YOUR_TURN_PUBLIC_ORIGIN": origin,
            "QPRO_BACKUP_DIR": str(path / "backups"),
            "QPRO_BACKUP_PASSPHRASE": secrets.token_urlsafe(),
        }
        with patch.dict(os.environ, env), patch("your_turn.serve.run") as run:
            release.start()
            app = run.call_args.args[0]
            with app.app_context():
                db.issue()
            release.start()
            self.assertEqual(run.call_count, 2)
            backup = next((path / "backups").glob("pre-release-*.qpro"))
            app = run.call_args.args[0]
            client = app.test_client()
            for age, expected in ((None, 503), (0, 200), (121, 503)):
                if age is not None:
                    with app.app_context(), directory.directory() as conn:
                        conn.execute("UPDATE worker_status SET heartbeat=unixepoch()-?", (age,))
                response = client.get("/health", base_url=origin)
                self.assertEqual(response.status_code, expected)
            with app.app_context():
                maintenance.restore(backup, path / "restore")
            with closing(sqlite3.connect(path / "restore/queue.sqlite3")) as conn:
                self.assertEqual(conn.execute("SELECT number FROM tickets").fetchone(), (1,))

    def test_reassignment_between_polls_includes_new_counter_and_repeat(self):
        self.issue()
        self.post(CALL.format(1))
        headers = {"X-Display-Details": "1"}
        previous = self.client.get("/api/board", headers=headers)
        for action in ("missed", "restore"):
            self.assertEqual(self.post(f"{ISSUE}/1/{action}").status_code, 204)
        self.post(CALL.format(2))
        current = self.client.get("/api/board", headers=headers)
        self.assertEqual(previous.headers["X-Ticket-Series"], current.headers["X-Ticket-Series"])
        self.assertEqual(current.json["calls"], [{"counter": 2, "number": 1}])
        self.assertEqual(current.json["repeats"], {"1": 1})

    def test_checkout_retry_mismatch_and_duplicate_delivery(self):
        admin = self.create("green")
        self.form(self.root, "/business/plans", plan="Plus", seats=5, branches=3, price=20, days=30)
        self.form(self.root, "/business/invoice", code="green", plan="Plus")
        with self.app.app_context():
            uid = directory.directory().execute("SELECT id FROM invoices").fetchone()[0]
        self.app.config["PUBLIC_ORIGIN"] = "https://example.org"
        env = {"QPRO_STRIPE_KEY": "test", "QPRO_STRIPE_WEBHOOK": secrets.token_urlsafe()}
        with (
            patch.dict(os.environ, env),
            patch("stripe.checkout.Session.create") as create,
            patch("stripe.Webhook.construct_event") as signed,
        ):

            def event(kind, **fields):
                signed.return_value = {
                    "type": "checkout.session." + kind,
                    "data": {"object": fields},
                }
                return admin.post("/stripe/events").status_code

            for attempt in range(2):
                key = f"cs_test_{attempt}"
                create.return_value = SimpleNamespace(
                    id=key, url="https://checkout.stripe.com/test"
                )
                self.assertEqual(self.form(admin, "/billing/checkout/" + uid).status_code, 200)
                self.assertEqual(
                    create.call_args.kwargs["idempotency_key"], f"qpro-{uid}-{attempt}"
                )
                if not attempt:
                    self.assertEqual(event("expired", id=key), 204)
                    self.assertEqual(event("expired", id=key), 204)
            self.assertEqual(event("completed", id=key), 400)
            details = dict(id=key, currency="inr", client_reference_id=uid, payment_status="paid")
            self.assertEqual(event("completed", amount_total=1, **details), 400)
            self.assertEqual(event("completed", amount_total=2000, **details), 204)
            self.assertEqual(event("completed", amount_total=2000, **details), 204)
        with self.app.app_context():
            conn = directory.directory()
            self.assertEqual(
                conn.execute(
                    "SELECT count(*) FROM events WHERE action='Payment recorded'"
                ).fetchone()[0],
                1,
            )

    def test_sign_in_budget_is_scoped_by_address(self):
        guest = self.app.test_client()
        guest.get("/login")
        with self.app.app_context(), directory.directory() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO failures VALUES (?,100,unixepoch()+300)",
                (directory.digest("sign-in/127.0.0.1"),),
            )
        data = dict(
            organization="local", username="staff", password=self.settings["STAFF_PASSWORD"]
        )
        self.assertEqual(self.form(guest, "/login", **data).status_code, 429)
        other = guest.post(
            "/login",
            data=data,
            headers=self.csrf(guest),
            environ_overrides={"REMOTE_ADDR": "192.0.2.12"},
        )
        self.assertEqual(other.status_code, 303)

    def test_maintenance_continues_for_healthy_workspaces(self):
        first, second = self.create("alpha"), self.create("zulu")
        self.issue_for(second)
        self.form(second, CALL.format(1))
        self.form(second, f"{ISSUE}/1/close")
        with self.app.app_context():
            maintenance.maintain()
            ids = dict(directory.directory().execute("SELECT code,id FROM organizations"))
            with (
                closing(
                    db.connect_queue(directory.queue_path(ids["zulu"]), expected=ids["zulu"])
                ) as conn,
                conn,
            ):
                conn.execute("UPDATE preferences SET retention=30")
                conn.execute("UPDATE tickets SET expires_at=1,updated_at=1")
            path = directory.queue_path(ids["alpha"])
            saved = path.with_suffix(".offline")
            path.rename(saved)
            try:
                with (
                    self.assertLogs(self.app.logger, level="ERROR"),
                    self.assertRaises(sqlite3.Error),
                ):
                    maintenance.maintain()
                self.assertIsNone(
                    directory.directory()
                    .execute("SELECT maintenance FROM worker_status")
                    .fetchone()[0]
                )
                with closing(
                    db.connect_queue(directory.queue_path(ids["zulu"]), expected=ids["zulu"])
                ) as conn:
                    self.assertEqual(conn.execute("SELECT count(*) FROM tickets").fetchone()[0], 0)
            finally:
                saved.rename(path)
            maintenance.maintain()
        self.assertEqual(first.get(QUEUE).status_code, 200)
        self.assertEqual(second.get(QUEUE).status_code, 200)

    def test_four_queues_during_encrypted_backup(self):
        admins = [self.create(slug) for slug in ("winter", "spring", "summer", "autumn")]
        name = self.app.config["SESSION_COOKIE_NAME"]
        cookies = [admin.get_cookie(name).value for admin in admins]
        storage = self.settings["DATABASE"].parent
        backup = storage / "busy.qpro"

        def client(org):
            # A new client per thread, sharing only the organization's signed cookie.
            view = self.app.test_client()
            view.set_cookie(name, cookies[org])
            return view

        def issue(index):
            number, token = self.issue_for(client(index % 4))
            ticket = self.app.test_client().get("/api/ticket", headers=bearer(token))
            self.assertEqual(ticket.status_code, 200)
            self.assertEqual(ticket.json["number"], number)
            return number

        def serve(index):
            view = client(index % 4)
            counter = index // 4 + 1
            served = []
            for _ in range(20):
                result = self.form(view, CALL.format(counter))
                self.assertEqual(result.status_code, 200)
                served.append(result.json["number"])
                self.assertEqual(self.form(view, CLOSE.format(result.json["id"])).status_code, 204)
            return served

        with ThreadPoolExecutor(max_workers=16) as pool:
            issued = list(pool.map(issue, range(160)))
            jobs = [pool.submit(serve, index) for index in range(8)]
            with self.app.app_context():
                maintenance.snapshot(backup)
            for index in range(4):
                self.assertEqual(sorted(issued[index::4]), list(range(1, 41)))
                served = jobs[index].result() + jobs[index + 4].result()
                self.assertEqual(sorted(served), list(range(1, 41)))
                state = client(index).get(QUEUE).json
                self.assertFalse(state["waiting"])
                self.assertEqual(state["numbering"]["next_number"], 41)

        target = storage / "restored"
        with self.app.app_context():
            maintenance.restore(backup, target)
        clone = create_app({**self.settings, "DATABASE": target / "test.sqlite3"})
        with clone.app_context():
            db.ensure_schema()
            queues = set(directory.active_queues()) - {directory.LOCAL}
            self.assertEqual(len(queues), 4)
            for org in queues:
                with closing(db.connect_queue(directory.queue_path(org), expected=org)) as conn:
                    self.assertEqual(conn.execute("SELECT count(*) FROM tickets").fetchone()[0], 40)
                    self.assertFalse(conn.execute("PRAGMA foreign_key_check").fetchall())
