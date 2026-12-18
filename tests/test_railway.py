"""Run the Railway launcher against disposable storage and a real HTTP listener."""

import os
import secrets
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from unittest.mock import patch

import requests
from waitress import create_server

from your_turn import db, maintenance, serve


class RailwayTests(unittest.TestCase):
    def setUp(self):
        volume = tempfile.TemporaryDirectory()
        self.addCleanup(volume.cleanup)
        self.domain = "queue-test.up.railway.app"
        self.mount = Path(volume.name)
        settings = patch.dict(
            os.environ,
            {
                "RAILWAY_SERVICE_ID": "example",
                "RAILWAY_VOLUME_MOUNT_PATH": volume.name,
                "RAILWAY_PUBLIC_DOMAIN": self.domain,
                "PORT": "8212",
            },
            clear=True,
        )
        settings.start()
        self.addCleanup(settings.stop)

    def test_configuration_and_persistence(self):
        with patch.object(serve, "run") as run:
            serve.main()
        app = run.call_args.args[0]
        self.assertEqual(
            run.call_args.kwargs,
            {
                "host": "0.0.0.0",
                "port": 8212,
                "trusted_proxy": "*",
            },
        )
        self.assertEqual(app.config["PUBLIC_ORIGIN"], "https://" + self.domain)
        self.assertEqual(app.config["DATABASE"], self.mount / "queue.sqlite3")
        with app.app_context():
            _, token = db.issue()
        restarted = serve.railway_service()
        with restarted.app_context():
            self.assertEqual(db.find_ticket(token)["number"], 1)
        for key in ("VAPID_PUBLIC_KEY", "SECRET_KEY", "STAFF_PASSWORD"):
            self.assertTrue(app.config[key] == restarted.config[key])

    def test_no_fallback_to_ephemeral_storage(self):
        with patch.dict(os.environ, {"YOUR_TURN_DATA_DIR": str(self.mount.parent)}):
            with self.assertRaises(SystemExit):
                serve.railway_service()
        del os.environ["RAILWAY_VOLUME_MOUNT_PATH"]
        with self.assertRaises(SystemExit):
            serve.railway_service()
        self.assertFalse(list(self.mount.iterdir()))

    def test_invalid_port_and_probe_isolation(self):
        for port in ("", "0", "-1", "65536", "abc"):
            with patch.dict(os.environ, {"PORT": port}), patch.object(serve, "run") as run:
                with self.assertRaises(SystemExit):
                    serve.main()
                run.assert_not_called()
        self.assertFalse(list(self.mount.iterdir()))
        client = serve.railway_service().test_client()
        probe = "http://healthcheck.railway.app"
        self.assertEqual(client.head("/healthz", base_url=probe).status_code, 200)
        self.assertEqual(client.post("/healthz", base_url=probe).status_code, 400)
        self.assertEqual(client.get("/health", base_url=probe).status_code, 400)
        (self.mount / "queue.sqlite3").rename(self.mount / "offline.sqlite3")
        result = client.get("/healthz", base_url=probe)
        self.assertEqual(result.status_code, 503)
        self.assertNotIn(str(self.mount), result.text)
        self.assertFalse((self.mount / "queue.sqlite3").exists())

    def test_domain_required(self):
        with patch.dict(os.environ, {"RAILWAY_PUBLIC_DOMAIN": "healthcheck.railway.app"}):
            with self.assertRaises(SystemExit):
                serve.railway_service()
        del os.environ["RAILWAY_PUBLIC_DOMAIN"]
        with self.assertRaises(SystemExit):
            serve.railway_service()
        os.environ["YOUR_TURN_PUBLIC_ORIGIN"] = "https://example.org"
        self.assertEqual(serve.railway_service().config["PUBLIC_ORIGIN"], "https://example.org")

    def test_fresh_workspace_release_preserves_previous_volume(self):
        # A first deployment must not upgrade the demo database in the mount root.
        prior = self.mount / "queue.sqlite3"
        prior.write_bytes(b"untouched demo database")
        data = self.mount / "workspaces"
        origin = "https://" + self.domain
        accounts = [
            ("platform", "superadmin", "YOUR_TURN_SUPER_ADMIN_PASSWORD"),
            ("local", "admin", "YOUR_TURN_LOCAL_ADMIN_PASSWORD"),
            ("local", "staff", "YOUR_TURN_STAFF_PASSWORD"),
        ]
        passwords = {key: secrets.token_urlsafe(32) for _, _, key in accounts}
        os.environ.update(
            passwords,
            YOUR_TURN_DATA_DIR=str(data),
            QPRO_BACKUP_PASSPHRASE=secrets.token_urlsafe(32),
        )
        app = serve.railway_service()
        with app.app_context():
            self.assertEqual(db.queue()["numbering"], {"series": 0, "next_number": 1})
            self.assertEqual(db.issue()[0], 1)
            maintenance.maintain()
            (backup,) = (data / "backups").glob("*.qpro")
            restored = self.mount / "restored"
            maintenance.restore(backup, restored)
        for path in (data, restored):
            os.environ["YOUR_TURN_DATA_DIR"] = str(path)
            restarted = serve.railway_service()
            with restarted.app_context():
                self.assertEqual(db.queue()["numbering"]["next_number"], 2)
            for org, username, key in accounts:
                client = restarted.test_client()
                client.get("/login", base_url=origin)
                with client.session_transaction(base_url=origin) as cookie:
                    csrf = cookie["csrf"]
                login = client.post(
                    "/login",
                    base_url=origin,
                    data=dict(
                        organization=org, username=username, password=passwords[key], csrf=csrf
                    ),
                )
                self.assertEqual(login.status_code, 303)
                for endpoint, allowed in (
                    ("/platform", org == "platform"),
                    ("/team", username == "admin"),
                    ("/api/staff/queue", org == "local"),
                ):
                    response = client.get(endpoint, base_url=origin)
                    self.assertEqual(response.status_code, 200 if allowed else 403)
        self.assertEqual(prior.read_bytes(), b"untouched demo database")
        self.assertFalse(list(data.glob("*password.txt")))

    def test_edge_and_health_probe(self):
        app = serve.railway_service()
        with patch.object(serve, "serve") as listener:
            serve.run(app, host="127.0.0.1", port=0, trusted_proxy="*")
        self.assertEqual(listener.call_args.kwargs["trusted_proxy_headers"], {"x-forwarded-proto"})
        server = create_server(app, **listener.call_args.kwargs)
        thread = Thread(target=server.run, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.effective_port}"
            with requests.Session() as session:
                session.trust_env = False

                def get(path, host, **headers):
                    return session.get(
                        base + path,
                        headers={"Host": host, **headers},
                        timeout=5,
                        allow_redirects=False,
                    )

                probe = "healthcheck.railway.app"
                self.assertEqual(get("/healthz", probe).status_code, 200)
                self.assertEqual(get("/login", probe).status_code, 400)
                self.assertEqual(get("/login", self.domain).status_code, 400)
                edge = {"X-Forwarded-Proto": "https", "X-Forwarded-Host": "evil.example"}
                self.assertEqual(get("/login", "evil.example", **edge).status_code, 400)
                self.assertEqual(get("/api/staff/queue", self.domain, **edge).status_code, 401)
                self.assertEqual(get("/api/board", self.domain, **edge).status_code, 401)
                login = get("/login", self.domain, **edge)
                self.assertEqual(login.status_code, 200)
                self.assertIn("Secure", login.headers["Set-Cookie"])
        finally:
            server.close()
            thread.join(timeout=5)
