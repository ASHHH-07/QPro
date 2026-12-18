import base64
import hashlib
import secrets
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

from your_turn import create_app
from your_turn.db import get_db

ISSUE = "/api/staff/tickets"
QUEUE = "/api/staff/queue"
RESET = QUEUE + "/reset"
CALL = "/api/staff/counters/{}/call-next"
CLOSE = "/api/staff/tickets/{}/close"


class QueueCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.settings = {
            "TESTING": True,
            "SECRET_KEY": secrets.token_hex(),
            "STAFF_PASSWORD": secrets.token_urlsafe(),
            "DATABASE": Path(directory.name) / "test.sqlite3",
            "DEMO_HOST": None,
        }
        self.start()

    def start(self):
        self.app = create_app(self.settings)
        result = self.app.test_cli_runner().invoke(args=["init-db"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.client, self.headers = self.sign_in()

    def sign_in(self, origin="http://localhost"):
        client = self.app.test_client()
        client.get("/login", base_url=origin)
        with client.session_transaction(base_url=origin) as session:
            csrf = session["csrf"]
        response = client.post(
            "/login",
            base_url=origin,
            data={
                "username": "staff",
                "password": self.settings["STAFF_PASSWORD"],
                "csrf": csrf,
            },
        )
        self.assertEqual(response.status_code, 303)
        with client.session_transaction(base_url=origin) as session:
            return client, {"X-CSRF-Token": session["csrf"]}

    def post(self, path):
        return self.client.post(path, headers=self.headers)

    def issue(self, category=None):
        response = (
            self.post(ISSUE)
            if category is None
            else self.client.post(ISSUE, headers=self.headers, json={"category": category})
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.cache_control.no_store, True)
        url = urlsplit(response.json["link"])
        self.assertEqual((url.path, url.query), ("/ticket", ""))
        return url.fragment

    def ticket(self, token, status=200):
        response = self.app.test_client().get(
            "/api/ticket", headers={"Authorization": f"Bearer {token}"}
        )
        self.assertEqual(response.status_code, status)
        self.assertTrue(response.cache_control.no_store)
        return response.json

    def race(self, paths):
        staff = [self.sign_in() for _ in paths]
        barrier = threading.Barrier(len(paths), timeout=5)

        def request(path, credentials):
            client, headers = credentials
            barrier.wait()
            return client.post(path, headers=headers)

        with ThreadPoolExecutor(max_workers=len(paths)) as pool:
            return list(pool.map(request, paths, staff))


class QueueTests(QueueCase):
    def reset(self, revision):
        return self.client.post(
            RESET, headers=self.headers, json={"revision": revision, "confirm": True}
        )

    def test_reset_preserves_counters_and_isolates_old_tickets(self):
        created = self.client.post(
            "/api/staff/counters",
            headers=self.headers,
            json={"name": "Pharmacy", "category": "Priority"},
        )
        self.assertEqual(created.status_code, 201)
        counters = self.client.get(QUEUE).json["counters"]
        old, waiting = self.issue("Normal"), self.issue("Priority")
        call = self.post(CALL.format(2)).json
        before = self.client.get(QUEUE).json
        self.assertEqual(self.reset(before["revision"]).status_code, 204)
        self.start()
        after = self.client.get(QUEUE).json
        self.assertEqual(after["counters"], counters)
        self.assertFalse(after["waiting"])
        self.assertFalse(self.client.get("/api/board").json["calls"])
        fresh = self.issue("Normal")
        self.assertEqual(self.ticket(fresh)["number"], 1)
        self.assertEqual(self.ticket(self.issue("Priority"))["number"], 2)
        self.assertEqual(
            self.client.post(
                CALL.format(1), headers=self.headers, json={"run": before["run"]}
            ).status_code,
            409,
        )
        self.assertEqual(self.post(CALL.format(1)).json["number"], 1)
        self.assertEqual(self.post(CLOSE.format(call["id"])).status_code, 409)
        self.assertEqual(self.ticket(fresh)["status"], "called")
        for token in (old, waiting):
            self.assertEqual(self.ticket(token)["status"], "closed")
            self.assertIsNone(self.ticket(token)["counter"])
        with self.app.app_context():
            self.assertFalse(get_db().execute("PRAGMA foreign_key_check").fetchall())

    def test_reset_requires_current_confirmation(self):
        self.assertEqual(self.post(RESET).status_code, 400)
        self.assertEqual(self.reset(False).status_code, 400)
        revision = self.client.get(QUEUE).json["revision"]
        self.assertEqual(
            self.client.post(RESET, headers=self.headers, json={"revision": revision}).status_code,
            400,
        )
        token = self.issue()
        self.assertEqual(self.reset(revision).status_code, 409)
        self.assertEqual(self.ticket(token)["status"], "waiting")
        current = self.client.get(QUEUE).json["revision"]
        self.assertEqual(self.reset(current).status_code, 204)
        self.assertEqual(self.reset(current).status_code, 409)
        results = self.race([ISSUE] * 4)
        self.assertEqual(sorted(r.json["number"] for r in results), [1, 2, 3, 4])

    def test_concurrent_end_of_day_operations(self):
        peer = self.sign_in()
        for action in (ISSUE, CALL.format(1), RESET):
            with self.subTest(action=action):
                token = self.issue()
                state = self.client.get(QUEUE).json
                confirm = {"revision": state["revision"], "confirm": True}
                barrier = threading.Barrier(2, timeout=5)

                def send(client, headers, path, data):
                    barrier.wait()
                    return client.post(path, headers=headers, json=data)

                with ThreadPoolExecutor(max_workers=2) as pool:
                    reset = pool.submit(send, self.client, self.headers, RESET, confirm)
                    competing = pool.submit(
                        send, *peer, action, confirm if action == RESET else {"run": state["run"]}
                    )
                results = [reset.result().status_code, competing.result().status_code]
                self.assertEqual(results.count(409), 1)
                if results[0] == 204 or action == RESET:
                    self.assertEqual(self.ticket(token)["status"], "closed")
                    self.assertEqual(self.client.get(QUEUE).json["run"], state["run"] + 1)
                else:
                    self.assertEqual(results[1], 201 if action == ISSUE else 200)
                    self.assertNotEqual(self.ticket(token)["status"], "closed")
                    self.assertEqual(
                        self.reset(self.client.get(QUEUE).json["revision"]).status_code, 204
                    )

    def test_upgrade_preserves_prior_ticket_and_call(self):
        token = self.issue()
        self.post(CALL.format(2))
        # Restore the previous global number constraint with a live call.
        with self.app.app_context():
            db = get_db()
            db.executescript("""
                PRAGMA foreign_keys = OFF;
                CREATE TABLE previous_tickets (
                    id INTEGER PRIMARY KEY, number INTEGER NOT NULL UNIQUE,
                    category TEXT, token_hash BLOB, status TEXT, issued_at INTEGER,
                    updated_at INTEGER, expires_at INTEGER
                );
                INSERT INTO previous_tickets
                    SELECT id, number, category, token_hash, status, issued_at, updated_at, expires_at
                    FROM tickets;
                DROP TABLE tickets;
                ALTER TABLE previous_tickets RENAME TO tickets;
                DROP TABLE queue_state;
                PRAGMA user_version = 2;
            """)
        self.start()
        self.assertEqual(self.ticket(token)["counter"], 2)
        self.assertEqual(self.ticket(self.issue())["number"], 2)
        self.assertEqual(self.reset(self.client.get(QUEUE).json["revision"]).status_code, 204)
        self.assertEqual(self.ticket(self.issue())["number"], 1)
        self.assertEqual(self.ticket(token)["status"], "closed")

    def test_lifecycle_and_restart(self):
        first, second = self.issue(), self.issue()
        self.assertNotEqual(first, second)
        call = self.post(CALL.format(2)).json
        self.assertEqual(call["number"], 1)
        expected = {"calls": [{"counter": 2, "number": 1}]}
        self.assertEqual(self.app.test_client().get("/api/board").json, expected)
        self.assertEqual(self.ticket(first)["status"], "called")
        self.assertEqual(self.ticket(first)["counter"], 2)
        self.assertEqual(self.ticket(second)["status"], "waiting")
        self.assertIsNone(self.ticket(second)["counter"])

        self.assertEqual(self.post(CLOSE.format(call["id"])).status_code, 204)
        self.assertEqual(self.client.get("/api/board").json, {"calls": []})
        self.start()  # New Flask app and connections, same database. Re-run init-db.
        queue = self.client.get(QUEUE).json
        self.assertEqual([item["counter"] for item in queue["counters"]], [1, 2])
        self.assertTrue(all(item["ticket_id"] is None for item in queue["counters"]))
        self.assertEqual([item["number"] for item in queue["waiting"]], [2])
        self.assertEqual(self.ticket(first)["status"], "closed")
        self.assertIsNone(self.ticket(first)["counter"])
        self.assertEqual(self.ticket(second)["status"], "waiting")
        self.assertEqual(self.ticket(self.issue())["number"], 3)
        self.assertEqual(self.post(CALL.format(2)).json["number"], 2)

    def test_qr_is_inline_and_only_issued_once(self):
        response = self.post(ISSUE)
        prefix, encoded = response.json["qr"].split(",", 1)
        self.assertEqual(prefix, "data:image/png;base64")
        self.assertTrue(base64.b64decode(encoded, validate=True).startswith(b"\x89PNG"))
        self.assertTrue(response.cache_control.no_store)
        for path in ("/staff", QUEUE, "/api/board"):
            self.assertNotIn(encoded, self.client.get(path).get_data(as_text=True))

    def test_demo_host_requires_opt_in(self):
        origin = "http://192.168.1.20:5000"
        self.assertEqual(self.client.get("/board", base_url=origin).status_code, 400)
        self.settings["DEMO_HOST"] = "192.168.1.20"
        self.start()
        self.assertEqual(self.client.get("/board", base_url=origin).status_code, 200)
        staff, headers = self.sign_in(origin)
        ticket = staff.post(ISSUE, headers=headers, base_url=origin).json
        self.assertTrue(ticket["link"].startswith(origin + "/ticket#"))
        self.assertEqual(self.client.get("/board", base_url="http://192.168.1.21").status_code, 400)
        with self.assertRaises(ValueError):
            create_app({**self.settings, "DEMO_HOST": "0.0.0.0"})

    def test_two_counters_assign_different_tickets(self):
        self.issue()
        self.issue()
        calls = self.race([CALL.format(1), CALL.format(2)])
        self.assertEqual([result.status_code for result in calls], [200, 200])
        self.assertEqual({result.json["number"] for result in calls}, {1, 2})
        board = self.client.get("/api/board").json["calls"]
        self.assertCountEqual([call["counter"] for call in board], [1, 2])
        self.assertEqual({call["number"] for call in board}, {1, 2})
        self.assertEqual(self.client.get(QUEUE).json["waiting"], [])

    def test_single_counter_race_preserves_second_ticket(self):
        self.issue()
        second = self.issue()
        results = self.race([CALL.format(1)] * 2)
        self.assertCountEqual([result.status_code for result in results], [200, 409])
        self.assertEqual(self.ticket(second)["status"], "waiting")

    def test_concurrent_issue(self):
        results = self.race([ISSUE] * 5)
        self.assertEqual({result.json["number"] for result in results}, set(range(1, 6)))

    def test_conflicts_and_invalid_ids(self):
        self.assertEqual(self.post(CALL.format(1)).status_code, 409)
        self.assertEqual(self.post(CALL.format(3)).status_code, 404)
        self.assertEqual(self.post(CLOSE.format(2**64)).status_code, 404)
        self.assertEqual(self.post(CLOSE.format(999)).status_code, 404)
        self.issue()
        self.assertEqual(self.post(CLOSE.format(1)).status_code, 409)
        self.post(CALL.format(1))
        self.assertEqual(self.post(CALL.format(1)).status_code, 409)
        self.post(CLOSE.format(1))
        self.issue()
        self.post(CALL.format(1))
        self.assertEqual(self.post(CLOSE.format(1)).status_code, 409)
        self.assertEqual(self.client.get("/api/board").json["calls"][0]["number"], 2)

    def test_staff_and_csrf(self):
        anonymous = self.app.test_client()
        self.assertEqual(anonymous.get("/staff").location, "/login")
        self.assertEqual(anonymous.get(QUEUE).status_code, 401)
        for path in (ISSUE, RESET, CALL.format(1), CLOSE.format(1), "/logout"):
            self.assertEqual(anonymous.post(path).status_code, 401)
            self.assertEqual(self.client.post(path).status_code, 403)
            self.assertEqual(
                self.client.post(path, headers={"X-CSRF-Token": "wrong"}).status_code,
                403,
            )
        self.assertEqual(anonymous.post("/login").status_code, 403)
        anonymous.get("/login")
        with anonymous.session_transaction() as session:
            data = {"username": "staff", "password": "wrong", "csrf": session["csrf"]}
        self.assertEqual(anonymous.post("/login", data=data).status_code, 401)
        self.assertEqual(anonymous.get(QUEUE).status_code, 401)
        self.assertEqual(self.post("/logout").status_code, 303)
        self.assertEqual(self.post(ISSUE).status_code, 401)

    def test_private_access_and_expiry(self):
        token = self.issue()
        self.assertEqual(self.client.get("/api/ticket").status_code, 401)
        self.ticket("invalid", 401)
        self.ticket(secrets.token_urlsafe(32), 401)
        self.assertEqual(
            set(self.ticket(token)), {"number", "status", "counter", "category", "updated_at"}
        )
        for path in ("/board", "/ticket", "/api/board", QUEUE, "/staff"):
            self.assertNotIn(token, self.client.get(path).get_data(as_text=True))
        with self.app.app_context(), get_db() as db:
            value = db.execute("SELECT token_hash FROM tickets").fetchone()[0]
            self.assertEqual(value, hashlib.sha256(token.encode()).digest())
            db.execute("UPDATE tickets SET expires_at = 0")
        self.ticket(token, 401)
        self.assertEqual(self.post(CALL.format(1)).status_code, 200)

    def test_call_rollback(self):
        token = self.issue()
        with self.app.app_context(), get_db() as db:
            db.execute("""CREATE TRIGGER reject_call BEFORE INSERT ON calls
                          BEGIN SELECT RAISE(ABORT, 'failed insert'); END""")
        with self.assertLogs(self.app.logger, level="ERROR"):
            response = self.post(CALL.format(2))
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("failed insert", response.text)
        self.assertEqual(self.ticket(token)["status"], "waiting")
        self.assertEqual(self.client.get("/api/board").json, {"calls": []})
