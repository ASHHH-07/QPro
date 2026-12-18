"""Rehearse conversion of the clinic schema at 9e4a1c3 without touching operator data."""

import json
import os
import secrets
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from threading import Event
from unittest.mock import patch

from werkzeug.security import generate_password_hash

from your_turn import create_app, db, directory, maintenance, push
from your_turn.migrate_clinics import migrate

from .test_queue import CALL, CLOSE, ISSUE, QUEUE, RESET

FIXTURES = Path(__file__).parent / "fixtures"
KEY = "ba00123456789abc"


def seed(source, password):
    old = create_app(data_dir=source)
    tokens = {}
    for key, label in (("", "West"), (KEY, "East")):
        name = f"clinic-{key}.sqlite3" if key else "queue.sqlite3"
        with closing(sqlite3.connect(source / name)) as conn, conn:
            conn.executescript((FIXTURES / "clinic_schema.sql").read_text(encoding="utf8"))
            if not key:
                conn.executescript((FIXTURES / "clinic_directory.sql").read_text(encoding="utf8"))
                conn.execute("INSERT INTO clinics VALUES(?,?)", (KEY, "East Clinic"))
                hashed = generate_password_hash(password)
                conn.executemany(
                    "INSERT INTO staff_accounts VALUES(?,?,?,?,1)",
                    [
                        ("admin", KEY, hashed, 1),
                        ("desk.one", KEY, hashed, 1),
                        ("retired", KEY, hashed, 0),
                    ],
                )
            conn.execute("PRAGMA user_version=3")
            conn.execute("UPDATE queue_state SET run=2")
            conn.execute("INSERT INTO counters VALUES(1,1,?,'Normal')", (label,))
            tokens[key] = secrets.token_urlsafe(32)
            for i, status in [(1, "closed"), (2, "called")]:
                token = tokens[key] if i == 2 else secrets.token_urlsafe(32)
                conn.execute(
                    """INSERT INTO tickets VALUES(?,?,1,'Normal',?,?,unixepoch(),
                             unixepoch(),unixepoch()+86400)""",
                    (i, i, db.token_hash(token), status),
                )
            conn.execute("INSERT INTO calls VALUES(1,2,1,unixepoch(),NULL)")
            conn.execute(
                """INSERT INTO push_subscriptions VALUES(1,2,?,?,'auth','en',unixepoch()+86400)""",
                ("https://fcm.googleapis.com/fcm/send/" + label, old.config["VAPID_PUBLIC_KEY"]),
            )
            conn.execute("INSERT INTO pending_alerts VALUES(1,1)")
    return tokens


class ClinicConversion(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "old"
        self.target = Path(temp.name) / "new"
        self.password = secrets.token_urlsafe()
        environment = patch.dict(
            os.environ, {"YOUR_TURN_SUPER_ADMIN_PASSWORD": self.password}, clear=True
        )
        environment.start()
        self.addCleanup(environment.stop)
        self.tokens = seed(self.source, self.password)
        self.base = self.source / "queue.sqlite3"
        self.extra = self.source / f"clinic-{KEY}.sqlite3"

    def convert(self):
        saved = {p: p.read_bytes() for p in self.source.iterdir()}
        migrate(self.source, self.target)
        self.assertEqual(saved, {p: p.read_bytes() for p in self.source.iterdir()})
        self.app = create_app({"TESTING": True}, data_dir=self.target)

    def login(self, org, user, status=303, password=None):
        client = self.app.test_client()
        client.get("/login")
        with client.session_transaction() as session:
            data = dict(
                organization=org,
                username=user,
                password=password or self.password,
                csrf=session["csrf"],
            )
        self.assertEqual(client.post("/login", data=data).status_code, status)
        with client.session_transaction() as session:
            return client, {"X-CSRF-Token": session["csrf"]}

    def test_staff_access_history_and_alerts(self):
        self.convert()
        local, _ = self.login(
            "local", "staff", password=(self.source / "staff-password.txt").read_text()
        )
        desk, headers = self.login(KEY, "desk.one")
        peer, _ = self.login(KEY, "admin.staff")
        self.login(KEY, "admin", 401)
        self.login(KEY, "retired", 401)
        self.login("local", "desk.one", 401)
        self.assertEqual(peer.get("/team").status_code, 403)
        self.assertEqual(peer.get("/clinics").status_code, 403)
        self.assertEqual(desk.get("/api/board").status_code, 401)
        self.assertEqual(desk.get("/board/" + KEY).status_code, 404)
        self.assertEqual(desk.get(QUEUE).json["numbering"], {"series": 1, "next_number": 2})
        with self.app.app_context(), patch.object(push, "webpush") as send:
            self.assertFalse(
                db.get_db()
                .execute("SELECT 1 FROM sqlite_master WHERE name IN ('clinics','staff_accounts')")
                .fetchone()
            )
            self.assertTrue(push.send_round(Event()))
            self.assertEqual(send.call_count, 2)
            for call in send.call_args_list:
                label = call.kwargs["subscription_info"]["endpoint"].split("/")[-1]
                self.assertIn(label, json.loads(call.kwargs["data"])["body"])
        self.assertEqual(desk.post(ISSUE, headers=headers).json["number"], 2)
        current = peer.get(QUEUE).json
        self.assertEqual(len(current["waiting"]), 1)
        payload = dict(confirm=True, numbering=current["numbering"])
        self.assertEqual(desk.post(RESET, headers=headers, json=payload).status_code, 409)
        self.assertEqual(desk.post(CLOSE.format(2), headers=headers).status_code, 204)
        called = desk.post(CALL.format(1), headers=headers).json
        self.assertEqual(desk.post(CLOSE.format(called["id"]), headers=headers).status_code, 204)
        self.assertEqual(desk.post(RESET, headers=headers, json=payload).status_code, 200)
        self.assertEqual(peer.get(QUEUE).json["numbering"]["next_number"], 1)
        self.assertEqual(local.get(QUEUE).json["counters"][0]["ticket_id"], 2)

    def test_ticket_links_admin_scope_and_encrypted_restore(self):
        self.convert()
        owner, headers = self.login("platform", "superadmin")
        self.assertEqual(owner.get("/clinics").location, "/platform")
        self.assertEqual(owner.get(QUEUE).status_code, 403)
        self.assertEqual(
            owner.post(
                "/platform/" + KEY, headers=headers, data=dict(action="rename", name="Main Clinic")
            ).status_code,
            409,
        )
        self.assertEqual(
            owner.post(
                "/platform/" + KEY, headers=headers, data=dict(action="rename", name="North")
            ).status_code,
            303,
        )
        client = self.app.test_client()
        path = "/api/ticket/" + KEY
        token = self.tokens[KEY]
        auth = {"Authorization": "Bearer " + token}
        self.assertEqual(client.get(path, headers=auth).json["organization"], "North")
        self.assertEqual(client.get(path + "/push", headers=auth).status_code, 200)
        self.assertEqual(client.get("/api/ticket", headers=auth).status_code, 401)
        self.assertEqual(
            client.get(path, headers={"Authorization": "Bearer " + self.tokens[""]}).status_code,
            401,
        )
        with self.app.app_context():
            org = directory.legacy_org(KEY)
            backup = self.target / "copy.qpro"
            restored = self.target.parent / "restored"
            maintenance.snapshot(backup)
            maintenance.restore(backup, restored)
        combined = {"Authorization": "Bearer " + org + "." + token}
        self.assertEqual(client.get(path, headers=combined).status_code, 401)
        self.assertEqual(client.get("/api/ticket", headers=combined).json["counter_name"], "East")
        self.assertEqual(
            create_app(data_dir=restored).test_client().get(path, headers=auth).status_code, 200
        )
        owner.post("/platform/" + KEY, headers=headers, data=dict(action="suspend", confirm=KEY))
        self.assertEqual(client.get(path, headers=auth).status_code, 404)
        self.assertEqual(client.get("/api/ticket", headers=combined).status_code, 401)

    def test_refuse_in_place_partial_and_unknown_files(self):
        with (
            create_app(data_dir=self.source).app_context(),
            self.assertRaisesRegex(RuntimeError, "offline"),
        ):
            db.ensure_schema()
        for path in (self.source, self.source / "new"):
            with self.assertRaises(ValueError):
                migrate(self.source, path)
        self.extra.rename(self.source / "clinic-unknown.sqlite3")
        with self.assertRaises(ValueError):
            migrate(self.source, self.target)
        self.assertFalse(self.target.exists())

    def test_invalid_history_rolls_back(self):
        with closing(sqlite3.connect(self.extra)) as conn, conn:
            conn.execute("UPDATE queue_state SET run=1")
        with self.assertRaisesRegex(RuntimeError, "numbering"):
            migrate(self.source, self.target)
        self.assertFalse(self.target.exists())

    def test_empty_latest_run_survives(self):
        with closing(sqlite3.connect(self.base)) as conn, conn:
            conn.execute("UPDATE tickets SET status='closed'")
            conn.execute("UPDATE calls SET closed_at=unixepoch()")
            conn.execute("UPDATE queue_state SET run=3")
        self.convert()
        with self.app.app_context():
            self.assertEqual(db.queue()["numbering"], {"series": 2, "next_number": 1})
            self.assertEqual(db.issue()[0], 1)
