"""Exercise the real HTTPS proxy, server and browser with disposable demo data."""

import base64
import hashlib
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import requests
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from playwright.sync_api import expect, sync_playwright

from .browser_smoke import exercise


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def running(command, env):
    process = subprocess.Popen(command, env=env)
    try:
        yield process
    finally:
        process.terminate()
        process.wait(timeout=10)


def ready(directory, origin, processes):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if any(p.poll() is not None for p in processes):
            raise RuntimeError("The server or proxy exited during startup.")
        root = next(directory.rglob("root.crt"), None)
        if root:
            try:
                response = requests.get(origin + "/health", verify=str(root), timeout=2)
                if response.ok:
                    return response.json()
            except requests.ConnectionError:
                pass
        time.sleep(0.2)
    raise RuntimeError("The HTTPS service did not become ready.")


def rehearse(directory, caddy):
    port, backend = free_port(), free_port()
    while backend == port:
        backend = free_port()
    origin = f"https://127.0.0.1:{port}"
    data = directory / "queue"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("YOUR_TURN_", "RAILWAY_", "QPRO_"))}
    env.update(
        APPDATA=str(directory), XDG_DATA_HOME=str(directory), XDG_CONFIG_HOME=str(directory),
        YOUR_TURN_PUBLIC_ORIGIN=origin, YOUR_TURN_PORT=str(backend), YOUR_TURN_DATA_DIR=str(data),
    )
    server = [sys.executable, "-m", "your_turn.serve"]
    with running([caddy, "run", "--config", "Caddyfile"], env) as proxy:
        with running(server, env) as app:
            assert ready(directory, origin, (app, proxy))["worker"] == "recent"
            password = (data / "staff-password.txt").read_text().strip()
            cert = x509.load_pem_x509_certificate(next(directory.rglob("127.0.0.1.crt")).read_bytes())
            public = cert.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
            pin = base64.b64encode(hashlib.sha256(public).digest()).decode()
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    channel="chrome", args=["--ignore-certificate-errors-spki-list=" + pin]
                )
                exercise(browser, origin, password)
                # Leave a call active and restart the actual server underneath
                # the open desk. The same session and database should still work.
                desk = browser.new_page()
                desk.goto(origin + "/staff")
                desk.get_by_label("Username").fill("staff")
                desk.get_by_label("Password").fill(password)
                desk.get_by_role("button", name="Sign in").click()
                desk.locator("#issue").click()
                expect(desk.locator("#receipt")).to_be_visible()
                link = desk.locator("#link").input_value()
                assert link.startswith(origin + "/ticket#")
                desk.keyboard.press("Escape")
                desk.locator(".call").last.click()
                expect(desk.locator(".active").last).to_contain_text("Ticket 3")
                app.terminate()
                app.wait(timeout=10)
                with running(server, env) as restarted:
                    assert ready(directory, origin, (restarted, proxy))["worker"] == "recent"
                    display = browser.new_page()
                    display.goto(origin + desk.locator('a[href^="/display#"]').get_attribute("href"))
                    expect(display.locator(".calls")).to_contain_text("Ticket 3")
                    expect(display.locator(".calls")).to_contain_text("Counter 2")
                    visitor = browser.new_page()
                    visitor.goto(link)
                    expect(visitor.locator("#status")).to_have_text("Go to Counter 2")
                    desk.reload()
                    desk.locator(".finish").last.click()
                    expect(visitor.locator("#status")).to_have_text("Closed", timeout=8000)
                    browser.close()
    print("HTTPS rehearsal and server restart passed.")


if __name__ == "__main__":
    binary = shutil.which("caddy") or shutil.which("caddy", path=".venv/caddy")
    if not binary:
        raise SystemExit("Install Caddy on PATH or in .venv/caddy.")
    with tempfile.TemporaryDirectory() as temporary:
        rehearse(Path(temporary), binary)
