import json
import secrets
from threading import Event
from unittest.mock import patch
from urllib.parse import urlsplit

from your_turn import db, push
from .test_queue import CALL, ISSUE, QUEUE, RESET, QueueCase


class ClinicTests(QueueCase):
    def setUp(self):
        super().setUp()
        self.settings["OWNER_PASSWORD"] = self.app.config["OWNER_PASSWORD"] = secrets.token_urlsafe()
        self.owner, self.admin = self.login("owner", self.settings["OWNER_PASSWORD"])
        self.password = secrets.token_urlsafe()
        self.manage("create", name="Other clinic")
        with self.app.app_context():
            self.key = db.directory().execute("SELECT key FROM clinics WHERE key != ''").fetchone()[0]
        self.manage("add", clinic=self.key, username="second", password=self.password,
                    confirm=self.password)
        self.other, self.auth = self.login("second", self.password)

    def login(self, user, password, status=303):
        client = self.app.test_client()
        client.get("/login")
        with client.session_transaction() as session:
            token = session["csrf"]
        result = client.post("/login", data={"csrf": token, "username": user, "password": password})
        self.assertEqual(result.status_code, status)
        if status == 303:
            self.assertEqual(result.location, "/clinics" if user == "owner" else "/staff")
        with client.session_transaction() as session:
            return client, {"X-CSRF-Token": session["csrf"]}

    def manage(self, action, **data):
        result = self.owner.post("/clinics", headers=self.admin, data={"action": action, **data})
        self.assertEqual(result.status_code, 303)
        return self.owner.get("/clinics").text

    def test_separate_queues_boards_and_ticket_links(self):
        first = self.issue()
        result = self.other.post(ISSUE, headers=self.auth, json={"clinic": ""})
        second = urlsplit(result.json["link"])
        self.assertEqual(second.path, "/ticket/" + self.key)
        self.assertEqual(result.json["number"], 1)
        scoped = "/api/ticket/" + self.key
        for path, token in [(scoped, first), ("/api/ticket", second.fragment)]:
            for suffix in ("", "/push"):
                r = self.other.get(path + suffix, headers={"Authorization": "Bearer " + token})
                self.assertEqual(r.status_code, 401)
        self.assertEqual(self.other.get("/board/unregistered").status_code, 404)
        self.assertEqual(self.other.get("/api/board/unregistered").status_code, 404)
        self.other.post("/api/staff/counters", headers=self.auth,
                        json={"name": "Lab", "category": "Bloodwork"})
        self.other.post(CALL.format(2), headers=self.auth)
        self.assertEqual(self.other.get("/api/board").json["calls"], [])
        self.assertEqual(self.client.get("/api/board/" + self.key).json["calls"],
                         [{"number": 1, "counter": 2}])
        self.assertEqual(len(self.client.get(QUEUE + "?clinic=" + self.key).json["counters"]), 2)
        self.assertEqual(self.ticket(first)["status"], "waiting")
        self.start()
        self.assertEqual(self.ticket(first)["status"], "waiting")
        other, auth = self.login("SECOND", self.password)
        queue = other.get(QUEUE).json
        self.assertEqual(queue["counters"][2]["category"], "Bloodwork")
        self.assertEqual(other.post(RESET, headers=auth,
                                    json={"revision": queue["revision"]}).status_code, 204)
        self.assertEqual(self.ticket(first)["status"], "waiting")
        self.assertEqual(self.ticket(self.issue())["number"], 2)
        self.assertEqual(other.post(ISSUE, headers=auth, json={"category": "Normal"}).json["number"], 1)

    def test_same_clinic_shares_and_access_can_be_revoked(self):
        self.manage("add", clinic=self.key, username="partner", password=self.password,
                    confirm=self.password)
        partner, headers = self.login("partner", self.password)
        self.other.post(ISSUE, headers=self.auth)
        self.assertEqual(partner.get(QUEUE).json, self.other.get(QUEUE).json)
        self.assertEqual(partner.post(CALL.format(1), headers=headers).status_code, 200)
        self.assertEqual(self.other.get(QUEUE).json["counters"][0]["number"], 1)
        self.assertEqual(self.other.get(QUEUE, headers={"X-Desk-User": "partner"}).status_code, 401)
        self.manage("disable", clinic=self.key, username="partner")
        self.assertEqual(partner.get(QUEUE).status_code, 401)
        self.login("partner", self.password, 401)
        self.manage("enable", clinic=self.key, username="partner")
        self.assertEqual(partner.post(ISSUE, headers=headers).status_code, 401)
        self.login("partner", self.password)
        new = secrets.token_urlsafe()
        self.manage("password", clinic=self.key, username="second", password=new, confirm=new)
        self.assertEqual(self.other.post(ISSUE, headers=self.auth).status_code, 401)
        self.login("second", self.password, 401)
        self.login("second", new)
        with self.app.app_context():
            saved = db.directory().execute(
                "SELECT password_hash FROM staff_accounts WHERE username='second'"
            ).fetchone()[0]
            self.assertNotIn(new, saved)

    def test_owner_only_and_validation(self):
        self.assertEqual(self.app.test_client().get("/clinics").location, "/login")
        self.assertEqual(self.client.get("/clinics").status_code, 403)
        self.assertEqual(self.other.post("/clinics", headers=self.auth).status_code, 403)
        self.assertEqual(self.owner.post("/clinics").status_code, 403)
        self.assertEqual(self.owner.get(QUEUE).status_code, 401)
        self.assertEqual(self.owner.post(ISSUE, headers=self.admin).status_code, 401)
        self.assertIn("already in use", self.manage("create", name="Other CLINIC"))
        self.assertIn("reserved", self.manage("add", clinic="", username="owner"))
        self.assertIn("already in use", self.manage("add", clinic="", username="Second",
                                                  password=self.password, confirm=self.password))
        self.assertIn("12 to 128", self.manage("add", clinic="", username="test", password="short"))
        self.assertIn("do not match", self.manage("add", clinic="", username="test",
                                                  password=self.password))
        self.manage("rename", clinic=self.key, name="New name")
        self.assertIn("New name", self.other.get("/staff").text)
        self.assertIn("New name", self.client.get("/board/" + self.key).text)
        self.assertNotIn("New name", self.client.get("/staff").text)
        self.app.config["OWNER_PASSWORD"] = None
        self.assertEqual(self.owner.get("/clinics").location, "/login")
        self.login("owner", self.settings["OWNER_PASSWORD"], 401)

    def test_alert_sender_scopes_matching_ticket_ids(self):
        first = self.issue()
        second = urlsplit(self.other.post(ISSUE, headers=self.auth).json["link"]).fragment
        for suffix, token in [("", first), ("/" + self.key, second)]:
            response = self.client.put("/api/ticket" + suffix + "/push",
                headers={"Authorization": "Bearer " + token},
                json={"endpoint": "https://fcm.googleapis.com/fcm/send/test" + suffix.strip("/"),
                      "language": "en", "keys": {"p256dh": self.app.config["VAPID_PUBLIC_KEY"],
                                                 "auth": "A" * 22}})
            self.assertEqual(response.status_code, 204)
        self.other.post(CALL.format(2), headers=self.auth)
        self.post(CALL.format(1))
        stop = Event()
        with self.app.app_context(), patch.object(push, "webpush") as send:
            with patch.object(stop, "wait", side_effect=lambda _: stop.set()):
                push.process_alerts(stop)
            self.assertEqual(send.call_count, 2)
            for call in send.call_args_list:
                payload = json.loads(call.kwargs["data"])
                clinic = payload.get("clinic", "")
                self.assertTrue(call.kwargs["subscription_info"]["endpoint"].endswith("test" + clinic))
                self.assertEqual(payload["body"], "Go to Counter " + ("2" if clinic else "1"))
