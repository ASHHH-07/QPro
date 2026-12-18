import base64
import hashlib
import json
import time
from unittest.mock import patch

import requests

from your_turn import push
from your_turn.db import get_db

from .test_queue import CALL, CLOSE, QUEUE, RESET, QueueCase

URL = "/api/ticket/push"
ENDPOINT = "https://fcm.googleapis.com/fcm/send/test-device"


class PushTests(QueueCase):
    def setUp(self):
        super().setUp()
        self.token = self.issue()
        self.body = {
            "endpoint": ENDPOINT,
            "language": "en",
            "keys": {
                "p256dh": self.app.config["VAPID_PUBLIC_KEY"],
                "auth": base64.urlsafe_b64encode(bytes(16)).decode().rstrip("="),
            },
        }

    def change(self, method="PUT", token=None, status=204, **fields):
        result = self.client.open(
            URL, method=method, headers={"Authorization": "Bearer " + (token or self.token)},
            json={**self.body, **fields},
        )
        self.assertTrue(result.cache_control.no_store)
        self.assertEqual(result.status_code, status)

    def test_credentials_and_validation(self):
        for method in ["GET", "PUT", "DELETE"]:
            self.assertEqual(self.client.open(URL, method=method).status_code, 401)
            self.change(method, token="z" * 43, status=401)
        for endpoint in [
            None, [], "http://fcm.googleapis.com/fcm/send/test", "https://127.0.0.1/a",
            ENDPOINT + "?redirect=bad", ENDPOINT + "/../a",
            "https://web.push.apple.com@other.example/test",
            "https://fcm.googleapis.com:123/fcm/send/test",
            "https://web.push.apple.com.example.org/test",
        ]:
            self.change(endpoint=endpoint, status=400)
        for keys in [None, {}, {**self.body["keys"], "p256dh": "A" * 87}]:
            self.change(keys=keys, status=400)
        self.change(language="xx", status=400)
        self.change(expirationTime=0, status=400)
        self.change(endpoint="https://web.push.apple.com/valid")
        self.change(endpoint="https://updates.push.services.mozilla.com/wpush/v2/test")

    def test_isolation_language_restart_and_claim_once(self):
        other = self.issue()
        self.change()
        self.change(language="hi")
        self.change(token=other, endpoint=ENDPOINT + "-other")
        headers = {"X-Subscription-ID": hashlib.sha256(ENDPOINT.encode()).hexdigest()}
        for token, language in ((self.token, "hi"), (other, None)):
            headers["Authorization"] = "Bearer " + token
            result = self.client.get(URL, headers=headers)
            self.assertTrue(result.cache_control.no_store)
            self.assertEqual(result.json, {
                "publicKey": self.body["keys"]["p256dh"], "language": language
            })
        with patch.object(push, "webpush") as send:
            self.assertEqual(self.post(CALL.format(2)).status_code, 200)
            send.assert_not_called()
        self.change(status=409)
        self.start()
        self.assertEqual(self.app.config["VAPID_PUBLIC_KEY"], self.body["keys"]["p256dh"])
        with self.app.app_context(), patch.object(push, "webpush") as send:
            push.deliver(push.take_alert())
            self.assertIsNone(push.take_alert())
            send.assert_called_once()
            args = send.call_args.kwargs
            self.assertEqual(args["subscription_info"]["endpoint"], ENDPOINT)
            self.assertEqual(json.loads(args["data"]), {
                "title": "टिकट 1", "body": "काउंटर 2 पर जाएँ", "lang": "hi",
                "ref": hashlib.sha256(hashlib.sha256(self.token.encode()).digest()).hexdigest()[:32],
            })
            self.assertNotIn(self.token, args["data"])
            self.assertEqual(args["headers"]["Urgency"], "high")
            self.assertTrue(0 < args["ttl"] <= 60)

    def test_all_languages_and_pending_alert_migration(self):
        for language in self.app.config["LANGUAGES"]:
            self.change(language=language)
        self.change(language="ml")
        self.post(CALL.format(2))
        with self.app.app_context(), get_db() as db:
            db.execute("PRAGMA user_version = 1")
        self.start()
        with self.app.app_context(), patch.object(push, "webpush") as send:
            job = dict(push.take_alert())
            for code, messages in self.app.extensions["translations"].items():
                push.deliver(dict(job, language=code))
                payload = json.loads(send.call_args.kwargs["data"])
                self.assertEqual(payload["lang"], code)
                self.assertEqual(payload["title"], messages.get("Ticket", "Ticket") + " 1")
                self.assertIn(messages.get("Counter", "Counter") + " 2", payload["body"])
                self.assertNotIn("{", payload["body"])
            self.assertFalse(get_db().execute("PRAGMA foreign_key_check").fetchall())

    def test_rejected_numbering_reset_preserves_alerts(self):
        self.change()
        self.change(token=self.issue())
        self.post(CALL.format(2))
        state = self.client.get(QUEUE).json["numbering"]
        response = self.client.post(
            RESET, headers=self.headers, json={"numbering": state, "confirm": True}
        )
        self.assertEqual(response.status_code, 409)
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT count(*) FROM push_subscriptions").fetchone()[0], 2)
            self.assertIsNotNone(push.take_alert())

    def test_custom_counter_uses_public_number_in_push(self):
        self.post("/api/staff/counters/1/delete")
        added = self.client.post(
            "/api/staff/counters", headers=self.headers, json={"name": "Billing"}
        ).json
        self.change()
        self.post(CALL.format(added["id"]))
        with self.app.app_context(), patch.object(push, "webpush") as send:
            push.deliver(push.take_alert())
            payload = json.loads(send.call_args.kwargs["data"])
            self.assertEqual(payload["body"], "Go to Billing (Counter 1)")

    def test_opt_out_and_close_cascade(self):
        other = self.issue()
        self.change()
        self.change(token=other)
        self.change("DELETE")
        self.change("DELETE")
        stale = self.client.put(
            URL, headers={"Authorization": "Bearer " + self.token, "If-Match": "*"},
            json={**self.body, "language": "hi"},
        )
        self.assertEqual(stale.status_code, 412)
        self.post(CALL.format(1))
        with self.app.app_context():
            self.assertIsNone(push.take_alert())
        self.post(CALL.format(2))
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT count(*) FROM pending_alerts").fetchone()[0], 1)
        self.post(CLOSE.format(2))
        with self.app.app_context():
            for table in ("push_subscriptions", "pending_alerts"):
                self.assertIsNone(get_db().execute(f"SELECT * FROM {table}").fetchone())

    def test_expiry_and_stale_jobs(self):
        now = int(time.time())
        other = self.issue()
        self.change(expirationTime=(now + 20) * 1000)
        self.change(token=other)
        self.post(CALL.format(1))
        self.post(CALL.format(2))
        with self.app.app_context(), patch("time.time", return_value=now + 80):
            self.assertIsNone(push.take_alert())
            db = get_db()
            self.assertEqual(db.execute("SELECT ticket_id FROM push_subscriptions").fetchone()[0], 2)
            with db:
                db.execute("UPDATE tickets SET expires_at = 0")
            self.assertIsNone(push.take_alert())
            self.assertIsNone(db.execute("SELECT * FROM push_subscriptions").fetchone())
        self.change(status=401)

    def test_call_and_alert_are_atomic(self):
        self.change()
        with self.app.app_context(), get_db() as db:
            db.execute("""CREATE TRIGGER reject_job BEFORE INSERT ON pending_alerts
                          BEGIN SELECT RAISE(ABORT, 'failed insert'); END""")
        with self.assertLogs(self.app.logger, level="ERROR"):
            result = self.post(CALL.format(1))
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("failed insert", result.text)
        self.assertEqual(self.ticket(self.token)["status"], "waiting")
        self.assertEqual(self.client.get("/api/board").json["calls"], [])

    def test_encryption_and_invalidated_subscription(self):
        self.change()
        self.post(CALL.format(1))
        gone = requests.Response()
        gone.status_code = 410
        gone._content = b"expired"
        with self.app.app_context(), patch("requests.Session.post", return_value=gone) as post:
            push.deliver(push.take_alert())
            post.assert_called_once()
            self.assertFalse(post.call_args.kwargs["allow_redirects"])
            self.assertNotIn(b"Ticket", post.call_args.kwargs["data"])
            self.assertTrue(post.call_args.kwargs["headers"]["authorization"].startswith("vapid "))
            self.assertIsNone(get_db().execute("SELECT * FROM push_subscriptions").fetchone())

    def test_provider_failure_does_not_stop_queue_or_leak_data(self):
        self.change()
        self.change(token=self.issue(), endpoint=ENDPOINT + "2")
        self.post(CALL.format(1))
        with self.app.app_context(), patch.object(push, "webpush", side_effect=TimeoutError(ENDPOINT)):
            with self.assertLogs(self.app.logger, level="WARNING") as logs:
                push.deliver(push.take_alert())
            self.assertNotIn(ENDPOINT, str(logs.output))
            self.assertIsNone(push.take_alert())
        self.assertEqual(self.post(CLOSE.format(1)).status_code, 204)
        self.assertEqual(self.post(CALL.format(1)).json["number"], 2)
        with self.app.app_context():
            self.assertEqual(push.take_alert()["endpoint"], ENDPOINT + "2")
