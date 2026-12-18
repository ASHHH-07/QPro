"""Boundary tests with independent clients, overlapping identifiers and real databases."""

import base64
import re
import secrets
from threading import Event
from unittest.mock import patch
from urllib.parse import urlsplit

from your_turn import directory, push
from your_turn.db import get_db

from .test_push import ENDPOINT, URL
from .test_queue import CALL, CLOSE, ISSUE, QUEUE, QueueCase


def bearer(token):
    return {"Authorization": "Bearer " + token}


class OrganizationCase(QueueCase):
    def setUp(self):
        super().setUp()
        self.password = secrets.token_urlsafe()
        platform_key = self.settings["DATABASE"].with_name("super-admin-password.txt").read_text()
        self.root = self.login("platform", "superadmin", platform_key)

    def csrf(self, client):
        with client.session_transaction() as s:
            return {"X-CSRF-Token": s["csrf"]}

    def form(self, client, path, **data):
        return client.post(path, data=data, headers=self.csrf(client))

    def login(self, org, username="admin", password=None, status=303):
        client = self.app.test_client()
        client.get("/login")
        result = self.form(
            client,
            "/login",
            organization=org,
            username=username,
            password=password or self.password,
        )
        self.assertEqual(result.status_code, status)
        return client

    def invite_code(self, result):
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.cache_control.no_store)
        return re.search(r'id="invite" readonly dir="ltr" value="([\w-]+)"', result.text)[1]

    def activate(self, code, status=303):
        anon = self.app.test_client()
        anon.get("/activate")
        result = self.form(
            anon, "/activate", invite=code, password=self.password, confirm=self.password
        )
        self.assertEqual(result.status_code, status)

    def create(self, slug):
        result = self.form(self.root, "/platform", code=slug, name=slug.title())
        code = self.invite_code(result)
        self.activate(code)
        return self.login(slug)

    def display(self, client):
        return re.search(r'href="/display#([^"]+)"', client.get("/staff").text)[1]

    def issue_for(self, client):
        response = client.post(ISSUE, headers=self.csrf(client))
        self.assertEqual(response.status_code, 201)
        return response.json["number"], urlsplit(response.json["link"]).fragment


class OrganizationTests(OrganizationCase):
    def test_roles_and_invitation_boundary(self):
        request = self.form(self.root, "/platform", code="north", name="North")
        code = self.invite_code(request)
        self.assertNotIn(code, self.root.get("/platform").text)
        self.assertNotIn(
            code.encode(), self.settings["DATABASE"].with_suffix(".directory.sqlite3").read_bytes()
        )
        other = self.invite_code(self.form(self.root, "/platform/north", action="invite"))
        self.activate(code, 400)
        self.activate(other)
        self.activate(other, 400)
        admin = self.login("north")
        # A quick click before the modules attach must not silently lose an issue.
        self.assertIn('id="issue" aria-disabled="true"', admin.get("/staff").text)
        self.assertEqual(self.form(self.root, "/platform/north", action="invite").status_code, 409)
        for path in ("/staff", QUEUE, "/team"):
            self.assertEqual(self.root.get(path).status_code, 403)
        for path in (ISSUE, CLOSE.format(1), CALL.format(1), "/team", "/api/staff/counters"):
            self.assertEqual(self.form(self.root, path).status_code, 403)
        self.assertEqual(admin.get("/platform").status_code, 403)
        self.assertEqual(self.form(admin, "/platform/north", action="suspend").status_code, 403)
        self.assertEqual(admin.post("/team", data={"username": "staff"}).status_code, 403)
        self.assertEqual(self.client.get("/team").status_code, 403)
        self.assertEqual(self.client.get("/platform").status_code, 403)
        for slug in ("../test", "local", "platform", "north"):
            self.assertIn(
                self.form(self.root, "/platform", code=slug, name="Example").status_code, (400, 409)
            )
        self.assertEqual(
            self.form(self.root, "/platform/north", action="plan", plan="Plus").status_code, 400
        )
        self.assertEqual(self.form(self.root, "/business/plans").status_code, 404)
        for view in (self.root.get("/platform"), self.root.get("/business"),
                     admin.get("/workspace"), admin.get("/billing")):
            self.assertEqual(view.status_code, 200)
            self.assertNotRegex(view.text, r"(?i)\b(plans?|trial|standard|plus|renewals)\b")

    def test_same_access_after_legacy_expiry(self):
        admin = self.create("north")
        with self.app.app_context(), directory.directory() as conn:
            conn.execute("ALTER TABLE organizations ADD COLUMN until INTEGER")
            conn.execute("ALTER TABLE organizations ADD COLUMN plan TEXT DEFAULT 'Trial'")
            conn.execute("UPDATE organizations SET until=1 WHERE code='north'")
            conn.execute("DROP VIEW enabled_orgs")
            conn.execute("CREATE VIEW enabled_orgs AS SELECT *,plan AS tier,until AS valid_until "
                         "FROM organizations WHERE active=1")
        self.start()
        self.assertEqual(self.issue_for(admin)[0], 1)
        for i in range(6):
            self.invite_code(self.form(admin, "/team", username=f"staff{i}"))
        for slug in ("hill", "town"):
            self.invite_code(self.form(admin, "/branch", name=slug.title(), code=slug))
        self.assertEqual(self.form(self.root, "/platform/north", action="suspend",
                                   confirm="north").status_code, 303)
        self.assertEqual(admin.get(QUEUE).status_code, 401)

    def test_overlapping_ids_private_links_and_resets(self):
        legacy = self.issue()
        a, b = self.create("east"), self.create("west")
        self.assertEqual(self.ticket(legacy)["number"], 1)
        self.assertEqual(self.client.get("/api/board").status_code, 401)
        self.assertEqual(self.client.get("/board").status_code, 401)
        self.assertEqual(
            a.post(
                "/api/staff/counters/1/rename", headers=self.csrf(a), json={"name": "Private East"}
            ).status_code,
            204,
        )
        first, token = self.issue_for(a)
        second, other = self.issue_for(b)
        self.assertEqual((first, second), (1, 1))
        self.assertNotIn("Private East", b.get("/staff").text)
        self.assertNotIn("Private East", self.root.get("/platform").text)
        self.assertEqual(
            a.get(QUEUE, headers={"X-Desk-Session": self.csrf(b)["X-CSRF-Token"]}).status_code, 401
        )
        self.assertEqual(a.post(ISSUE, headers=self.csrf(b)).status_code, 403)
        self.assertEqual(self.form(a, CALL.format(1)).json["id"], 1)
        self.assertEqual(self.ticket(token)["status"], "called")
        self.assertEqual(self.ticket(other)["status"], "waiting")
        self.assertEqual(self.form(b, CLOSE.format(1)).status_code, 409)
        forged = other.split(".")[0] + "." + token.split(".")[1]
        self.ticket(forged, 401)
        self.ticket(token.split(".")[1], 401)
        self.assertEqual(self.client.get(URL, headers=bearer(forged)).status_code, 401)
        display = self.display(a)
        self.assertEqual(self.client.get("/api/display", headers=bearer(token)).status_code, 401)
        self.assertEqual(
            self.client.get("/api/display", headers=bearer(display)).json["calls"][0][
                "counter_name"
            ],
            "Private East",
        )
        self.assertEqual(
            self.client.get("/api/display", headers=bearer(self.display(b))).json["calls"], []
        )
        self.assertEqual(self.form(a, "/team/display", confirm="east").status_code, 303)
        self.assertEqual(self.client.get("/api/display", headers=bearer(display)).status_code, 401)
        self.assertEqual(self.form(a, CLOSE.format(1)).status_code, 204)
        state = a.get(QUEUE).json["numbering"]
        self.assertEqual(
            a.post(
                ISSUE + "/reset", headers=self.csrf(a), json={"confirm": True, "numbering": state}
            ).status_code,
            200,
        )
        self.assertEqual(self.issue_for(a)[0], 1)
        self.assertEqual(self.issue_for(b)[0], 2)
        self.start()
        self.assertEqual(self.ticket(token)["status"], "closed")
        self.assertEqual(len(self.login("west").get(QUEUE).json["waiting"]), 2)

    def test_member_scope_suspension_and_revocation(self):
        a, b = self.create("blue"), self.create("green")
        invite = self.invite_code(self.form(a, "/team", username="reception"))
        self.activate(invite)
        staff = self.login("blue", "reception")
        self.login("green", "reception", status=401)
        self.assertEqual(staff.get("/team").status_code, 403)
        self.assertEqual(staff.get("/platform").status_code, 403)
        _, token = self.issue_for(staff)
        display = self.display(a)
        path = re.search(r'action="(/team/\d+)"', a.get("/team").text)[1]
        for actor, status in [(b, 404), (self.root, 403), (staff, 403), (a, 303)]:
            self.assertEqual(
                self.form(actor, path, confirm="reception", action="disable").status_code, status
            )
        self.assertEqual(staff.get(QUEUE).status_code, 401)
        self.login("blue", "reception", status=401)
        self.assertEqual(self.form(self.root, "/platform/blue", action="suspend").status_code, 409)
        self.assertEqual(
            self.form(self.root, "/platform/blue", action="suspend", confirm="blue").status_code,
            303,
        )
        self.assertEqual(a.get(QUEUE).status_code, 401)
        self.login("blue", status=401)
        self.ticket(token, 401)
        self.assertEqual(self.client.get("/api/display", headers=bearer(display)).status_code, 401)
        self.assertEqual(self.issue_for(b)[0], 1)
        self.assertEqual(
            self.form(self.root, "/platform/blue", action="resume", confirm="blue").status_code, 303
        )
        self.assertEqual(a.get(QUEUE).status_code, 401)
        self.assertEqual(self.client.get("/api/display", headers=bearer(display)).status_code, 401)
        self.assertEqual(self.issue_for(self.login("blue"))[0], 2)

    def test_password_revokes_other_sessions_and_bootstrap(self):
        second, _ = self.sign_in()
        self.assertEqual(
            self.form(
                second,
                "/password",
                current=self.settings["STAFF_PASSWORD"],
                password=self.password,
                confirm=self.password,
            ).status_code,
            303,
        )
        self.assertEqual(self.client.get(QUEUE).status_code, 401)
        result = self.app.test_cli_runner().invoke(args=["init-db"])
        self.assertEqual(result.exit_code, 0)
        self.login("local", "staff", self.settings["STAFF_PASSWORD"], status=401)
        client = self.login("local", "staff")
        with self.app.app_context(), directory.directory() as conn:
            conn.execute("UPDATE sessions SET expires=0")
        self.assertEqual(client.get(QUEUE).status_code, 401)
        for i in range(11):
            self.login("unknown", status=429 if i == 10 else 401)

    def test_mismatched_queue_file_fails_closed(self):
        a, b = self.create("left"), self.create("right")
        self.issue_for(a)
        self.issue_for(b)
        with self.app.app_context():
            org = (
                directory.directory()
                .execute("SELECT id FROM organizations WHERE code='left'")
                .fetchone()[0]
            )
            path = directory.queue_path(org)
        with (
            patch.object(directory, "queue_path", return_value=path),
            self.assertLogs(self.app.logger, level="ERROR"),
        ):
            self.assertEqual(b.get(QUEUE).status_code, 503)
            self.assertEqual(self.form(b, ISSUE).status_code, 503)
        self.assertEqual(self.issue_for(a)[0], 2)

    def test_expired_invite_and_logout_cookie_replay(self):
        code = self.invite_code(self.form(self.root, "/platform", code="waiting", name="Waiting"))
        with self.app.app_context(), directory.directory() as conn:
            conn.execute("UPDATE accounts SET expires=0 WHERE invite IS NOT NULL")
        self.activate(code, 400)
        cookie = self.app.config["SESSION_COOKIE_NAME"]
        old = self.root.get_cookie(cookie).value
        self.assertEqual(self.form(self.root, "/logout").status_code, 303)
        self.root.set_cookie(cookie, old)
        self.assertEqual(self.root.get("/platform").location, "/login")

    def test_worker_uses_only_active_workspace(self):
        a, b = self.create("first"), self.create("second")
        for client, suffix in ((a, "one"), (b, "two")):
            _, token = self.issue_for(client)
            body = {
                "endpoint": ENDPOINT + suffix,
                "language": "en",
                "keys": {
                    "p256dh": self.app.config["VAPID_PUBLIC_KEY"],
                    "auth": base64.urlsafe_b64encode(bytes(16)).decode().rstrip("="),
                },
            }
            self.assertEqual(client.put(URL, headers=bearer(token), json=body).status_code, 204)
            self.assertEqual(self.form(client, CALL.format(1)).status_code, 200)
        self.form(self.root, "/platform/first", action="suspend", confirm="first")
        with self.app.app_context(), patch.object(push, "webpush") as send:
            self.assertTrue(push.send_round(Event()))
            self.assertFalse(push.send_round(Event()))
            send.assert_called_once()
            self.assertEqual(
                send.call_args.kwargs["subscription_info"]["endpoint"], ENDPOINT + "two"
            )
            self.assertEqual(get_db().execute("SELECT count(*) FROM tickets").fetchone()[0], 0)
