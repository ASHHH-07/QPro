import sqlite3
from contextlib import closing

from your_turn.db import get_db

from .test_queue import CALL, CLOSE, QUEUE, QueueCase

COUNTERS = "/api/staff/counters"


class CounterTests(QueueCase):
    def counters(self):
        return self.client.get(QUEUE).json["counters"]

    def change(self, path="", **values):
        return self.client.post(COUNTERS + path, json=values, headers=self.headers)

    def test_legacy_migration_and_number_reuse(self):
        self.settings["DATABASE"] = self.settings["DATABASE"].with_name("before.sqlite3")
        with closing(sqlite3.connect(self.settings["DATABASE"])) as old:
            old.executescript("""
                CREATE TABLE counters (id INTEGER PRIMARY KEY);
                INSERT INTO counters VALUES (1), (2);
            """)
        self.start()
        self.assertEqual([item["counter"] for item in self.counters()], [1, 2])
        first = self.issue()
        self.post(CALL.format(1))
        self.post(CLOSE.format(1))
        self.assertEqual(self.change("/1/delete").status_code, 204)
        self.start()
        self.assertEqual([item["counter"] for item in self.counters()], [2])
        added = self.change().json
        self.assertEqual(added, {"id": 3, "counter": 1, "name": None, "category": "Normal"})
        self.issue()
        self.assertEqual(self.post(CALL.format(1)).status_code, 404)
        self.assertEqual(self.post(CALL.format(3)).json["counter"], 1)
        self.assertEqual(self.ticket(first)["status"], "closed")
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT counter_id FROM calls WHERE id=1").fetchone()[0], 1)
            self.assertFalse(get_db().execute("PRAGMA foreign_key_check").fetchall())

    def test_staff_and_validation(self):
        for path in ("", "/1/delete", "/1/rename"):
            self.assertEqual(self.app.test_client().post(COUNTERS + path).status_code, 401)
            self.assertEqual(self.client.post(COUNTERS + path).status_code, 403)
        for name in ([], 3, "   ", "x" * 33, "a\x00b", "counter 2", "काउंटर 1"):
            self.assertEqual(self.change(name=name).status_code, 400)
        self.assertEqual(self.change("/1/rename").status_code, 400)
        self.assertEqual(self.change("/1/rename", name="  Front   Desk ").status_code, 204)
        self.assertEqual(self.counters()[0]["name"], "Front Desk")
        self.assertEqual(self.change(name="front desk").status_code, 409)
        self.assertEqual(self.change("/1/delete", previous=None).status_code, 409)
        self.assertEqual(self.change("/1/rename", name=None).status_code, 204)
        self.assertIsNone(self.counters()[0]["name"])

    def test_named_destination_and_busy_protection(self):
        self.assertEqual(self.change(name="दवा वितरण").status_code, 201)
        self.start()
        self.assertEqual(self.counters()[-1]["name"], "दवा वितरण")
        token = self.issue()
        self.assertEqual(self.post(CALL.format(3)).status_code, 200)
        self.assertEqual(self.change("/3/delete").status_code, 409)
        self.assertEqual(self.change("/3/rename", name="Other").status_code, 409)
        self.assertEqual(self.client.get("/api/board").json["calls"], [
            {"number": 1, "counter": 3, "counter_name": "दवा वितरण"}
        ])
        self.assertEqual(self.ticket(token)["counter_name"], "दवा वितरण")
        self.post(CLOSE.format(1))
        self.assertEqual(self.change("/3/delete").status_code, 204)
        self.assertNotIn("counter_name", self.ticket(token))

    def test_simultaneous_counter_changes(self):
        deleted = self.race([COUNTERS + "/1/delete", COUNTERS + "/2/delete"])
        self.assertCountEqual([r.status_code for r in deleted], [204, 409])
        self.assertEqual(len(self.counters()), 1)
        added = self.race([COUNTERS] * 3)
        self.assertEqual([r.status_code for r in added], [201] * 3)
        self.assertEqual([item["counter"] for item in self.counters()], [1, 2, 3, 4])
