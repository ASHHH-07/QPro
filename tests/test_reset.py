import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from urllib.parse import urlsplit

from your_turn.db import get_db, token_hash

from .test_counters import COUNTERS
from .test_queue import CALL, CLOSE, ISSUE, QUEUE, QueueCase

RESET = ISSUE + "/reset"


class NumberingTests(QueueCase):
    def state(self):
        return self.client.get(QUEUE).json["numbering"]

    def reset(self, state=None):
        payload = {"confirm": True, "numbering": state or self.state()}
        return self.client.post(RESET, json=payload, headers=self.headers)

    def test_reset_requires_staff_csrf_and_explicit_confirmation(self):
        state = self.state()
        self.assertEqual(self.app.test_client().post(RESET).status_code, 401)
        self.assertEqual(self.client.post(RESET).status_code, 403)
        for data in ({}, {"confirm": True}, {"numbering": state},
                     {"confirm": 1, "numbering": state},
                     {"confirm": True, "numbering": {"series": False, "next_number": 1}}):
            self.assertEqual(self.client.post(RESET, json=data, headers=self.headers).status_code, 400)
        self.assertEqual(self.state(), state)

    def test_reset_preserves_history_categories_and_links(self):
        self.client.post(COUNTERS, json={"category": "Lab", "name": "North"}, headers=self.headers)
        queue = self.client.get(QUEUE).json
        original = self.client.post(ISSUE, json={"category": "Lab"}, headers=self.headers).json
        token = urlsplit(original["link"]).fragment
        self.assertEqual(self.reset().status_code, 409)
        active = self.post(CALL.format(3)).json
        self.assertEqual(self.reset().status_code, 409)
        self.assertEqual(self.ticket(token)["status"], "called")
        self.post(CLOSE.format(active["id"]))
        self.assertEqual(self.reset(queue["numbering"]).status_code, 409)
        snapshot = self.state()
        self.assertEqual(self.reset(snapshot).status_code, 200)
        self.assertEqual(self.reset(snapshot).status_code, 409)
        self.start()
        self.assertEqual(self.client.get(QUEUE).json["counters"], queue["counters"])
        self.assertEqual(self.state()["next_number"], 1)
        one = self.client.post(ISSUE, json={"category": "Lab"}, headers=self.headers).json
        two = self.client.post(ISSUE, json={"category": "Normal"}, headers=self.headers).json
        self.assertEqual([one["number"], two["number"]], [1, 2])
        self.assertEqual(self.ticket(token)["status"], "closed")
        self.assertEqual(self.ticket(urlsplit(two["link"]).fragment)["status"], "waiting")
        self.assertEqual(self.post(CALL.format(3)).json["number"], 1)
        self.assertEqual(self.ticket(urlsplit(one["link"]).fragment)["counter_name"], "North")
        self.assertEqual(self.post(CLOSE.format(active["id"])).status_code, 409)
        self.assertEqual(self.client.get("/api/board").json["calls"][0]["number"], 1)
        self.start()
        self.assertEqual(self.state()["next_number"], 3)

    def test_upgrade_unused_zero_reset(self):
        with self.app.app_context(), get_db() as db:
            db.execute("UPDATE ticket_numbering SET series = 4, next_number = 0")
        self.start()
        self.assertEqual(self.state(), {"series": 4, "next_number": 1})
        self.assertEqual(self.ticket(self.issue())["number"], 1)
        self.start()
        self.assertEqual(self.ticket(self.issue())["number"], 2)

    def test_racing_issue_and_reset(self):
        self.issue()
        self.post(CALL.format(1))
        self.post(CLOSE.format(1))
        payload = {"confirm": True, "numbering": self.state()}
        barrier = threading.Barrier(2, timeout=5)

        def post(path, data, auth):
            client, headers = auth
            barrier.wait()
            return client.post(path, headers=headers, json=data)

        with ThreadPoolExecutor(max_workers=2) as pool:
            reset = pool.submit(post, RESET, payload, self.sign_in())
            issue = pool.submit(post, ISSUE, {}, self.sign_in())
        status = reset.result().status_code
        self.assertIn(status, (200, 409))
        self.assertEqual(issue.result().json["number"], 1 if status == 200 else 2)
        self.assertEqual(self.state()["next_number"], issue.result().json["number"] + 1)
        self.assertEqual(len(self.client.get(QUEUE).json["waiting"]), 1)

    def test_upgrade_keeps_existing_calls_and_pending_notifications(self):
        self.settings["DATABASE"] = self.settings["DATABASE"].with_name("v2.sqlite3")
        token = "x" * 43
        with closing(sqlite3.connect(self.settings["DATABASE"])) as db, db:
            db.executescript("""
                PRAGMA user_version = 2;
                CREATE TABLE counters (id INTEGER PRIMARY KEY, slot INTEGER UNIQUE,
                                       name TEXT, category TEXT DEFAULT 'Normal');
                INSERT INTO counters (id, slot) VALUES (1, 1), (2, 2);
                CREATE TABLE tickets (
                    id INTEGER PRIMARY KEY, number INTEGER UNIQUE CHECK(number > 0),
                    category TEXT, token_hash BLOB, status TEXT, issued_at INTEGER,
                    updated_at INTEGER, expires_at INTEGER);
                CREATE TABLE calls (
                    id INTEGER PRIMARY KEY, ticket_id INTEGER REFERENCES tickets(id),
                    counter_id INTEGER REFERENCES counters(id), called_at INTEGER, closed_at INTEGER);
                CREATE TABLE push_subscriptions (
                    id INTEGER PRIMARY KEY, ticket_id INTEGER REFERENCES tickets(id) ON DELETE CASCADE,
                    endpoint TEXT, p256dh TEXT, auth TEXT, language TEXT, expires_at INTEGER);
                CREATE TABLE pending_alerts (
                    call_id INTEGER REFERENCES calls(id),
                    subscription_id INTEGER REFERENCES push_subscriptions(id) ON DELETE CASCADE);
                INSERT INTO calls VALUES (23, 15, 1, 2, NULL);
                INSERT INTO push_subscriptions VALUES (9, 15, 'test', '', '', 'hi', 4102444800);
                INSERT INTO pending_alerts VALUES (23, 9);
            """)
            db.execute("INSERT INTO tickets VALUES (15, 48, 'Normal', ?, 'called', 1, 2, 4102444800)",
                       (token_hash(token),))
        self.start()
        self.assertEqual(self.state()["next_number"], 49)
        self.assertEqual(self.ticket(token)["counter"], 1)
        with self.app.app_context():
            db = get_db()
            self.assertEqual(tuple(db.execute("SELECT * FROM pending_alerts").fetchone()), (23, 9))
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(self.post(CLOSE.format(15)).status_code, 204)
        self.assertEqual(self.reset().status_code, 200)
        self.assertEqual(self.ticket(self.issue())["number"], 1)
        self.assertEqual(self.ticket(token)["status"], "closed")
