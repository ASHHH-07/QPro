"""Checks for the single-instance HTTPS configuration."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from your_turn import db
from your_turn.serve import hosted_app

ORIGIN = "https://queue.example.org"


class HostedTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name) / "private"
        clean = patch.dict(os.environ, {
            "YOUR_TURN_STAFF_PASSWORD": "",
            "YOUR_TURN_SUPER_ADMIN_PASSWORD": "",
            "YOUR_TURN_LOCAL_ADMIN_PASSWORD": "",
            "YOUR_TURN_SECRET_KEY": "",
            "YOUR_TURN_VAPID_KEY_FILE": "",
            "YOUR_TURN_DEMO_HOST": "192.168.1.10",
        })
        clean.start()
        self.addCleanup(clean.stop)
        self.app = hosted_app(ORIGIN, self.directory)

    def test_https_only_and_exact_origin(self):
        client = self.app.test_client()
        for origin in ("http://queue.example.org", "https://queue.example.org:9000",
                       "https://localhost", "https://192.168.1.10", "https://other.example.org"):
            self.assertEqual(client.get("/login", base_url=origin).status_code, 400)
        for value in ("", "http://queue.example.org", "https://host.test/path",
                      "https://*.example.org", "https://user@host", "https://host:65536"):
            with self.assertRaises(ValueError):
                hosted_app(value, self.directory)
        response = client.get("/login", base_url=ORIGIN)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Strict-Transport-Security", response.headers)
        cookie = response.headers["Set-Cookie"]
        for flag in ("__Host-", "Secure", "HttpOnly", "SameSite=Lax", "Path=/"):
            self.assertIn(flag, cookie)
        self.assertNotIn("Domain=", cookie)

    def test_restart_and_private_state(self):
        with self.app.app_context():
            _, token = db.issue()
            db.call_next(2)
            db.issue()
        restarted = hosted_app(ORIGIN, self.directory)
        for key in ("SECRET_KEY", "STAFF_PASSWORD", "VAPID_PUBLIC_KEY"):
            self.assertTrue(restarted.config[key] == self.app.config[key])
        with restarted.app_context():
            self.assertEqual(db.find_ticket(token)["counter"], 2)
            self.assertEqual(db.queue()["waiting"][0]["number"], 2)
        client = restarted.test_client()
        board = client.get("/api/board", base_url=ORIGIN)
        self.assertEqual(board.status_code, 401)
        self.assertEqual(client.get("/board", base_url=ORIGIN).status_code, 401)
        for path in ("/api/staff/tickets", "/api/staff/tickets/1/close",
                     "/api/staff/counters/1/call-next"):
            self.assertEqual(client.post(path, base_url=ORIGIN).status_code, 401)
        for name in ("staff-password.txt", "vapid.pem", "queue.sqlite3", "secret-key",
                     "local-admin-password.txt", "super-admin-password.txt", "queue.directory.sqlite3"):
            self.assertTrue((self.directory / name).is_file())
            self.assertEqual(client.get("/" + name, base_url=ORIGIN).status_code, 404)
        self.assertNotIn(token, client.get("/board", base_url=ORIGIN).text)

    def test_server_credentials_override_generated_values(self):
        directory = self.directory / "configured"
        with patch.dict(os.environ, {
            "YOUR_TURN_STAFF_PASSWORD": "temporary-test-password",
            "YOUR_TURN_SUPER_ADMIN_PASSWORD": "temporary-platform-password",
            "YOUR_TURN_LOCAL_ADMIN_PASSWORD": "temporary-local-password",
            "YOUR_TURN_SECRET_KEY": "temporary-test-key",
            "YOUR_TURN_VAPID_KEY_FILE": str(self.directory / "vapid.pem"),
        }):
            app = hosted_app(ORIGIN, directory)
        self.assertEqual(app.config["STAFF_PASSWORD"], "temporary-test-password")
        self.assertEqual(app.config["SECRET_KEY"], "temporary-test-key")
        self.assertEqual(app.config["VAPID_PUBLIC_KEY"], self.app.config["VAPID_PUBLIC_KEY"])
        self.assertCountEqual([f.name for f in directory.iterdir()],
                              ["queue.sqlite3", "queue.directory.sqlite3"])
