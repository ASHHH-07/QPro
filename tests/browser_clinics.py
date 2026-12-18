"""Chrome walkthrough of old QR links and competing desks after conversion."""

import os
import secrets
import tempfile
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from your_turn import create_app
from your_turn.migrate_clinics import migrate

from .browser_smoke import temporary_https
from .test_clinics import KEY, seed


def check(browser, origin, password, tokens):
    errors = []

    def page():
        tab = browser.new_page(locale="en-IN", viewport={"width": 375, "height": 810})
        tab.on("pageerror", lambda error: errors.append(str(error)))
        return tab

    def desk(user, organization=KEY):
        tab = page()
        tab.goto(origin + "/login")
        tab.locator("#organization").fill(organization)
        tab.locator("#username").fill(user)
        tab.locator("#password").fill(password)
        tab.get_by_role("button", name="Sign in").click()
        return tab

    visitor = page()
    visitor.goto(origin + "/ticket")
    visitor.locator("#private-link").fill(origin + "/ticket/" + KEY + "#" + tokens[KEY])
    visitor.locator("#open-ticket button").click()
    expect(visitor.locator("#status")).to_have_text("Go to East (Counter 1)")
    wrong = page()
    wrong.goto(origin + "/ticket/" + KEY + "#" + tokens[""])
    expect(wrong.locator("#status")).to_have_text("Ticket unavailable")
    other = page()
    other.goto(origin + "/ticket#" + tokens[""])
    expect(other.locator("#status")).to_have_text("Go to West (Counter 1)")

    platform = desk("superadmin", "platform")
    platform.goto(origin + "/clinics")
    expect(platform).to_have_url(origin + "/platform")
    platform.locator("summary", has_text="Manage " + KEY).click()
    platform.locator("#rename-" + KEY).fill("New East Clinic")
    platform.locator('button[value="rename"]:visible').click()
    expect(visitor.locator("#ticket-organization")).to_have_text("New East Clinic", timeout=8000)
    first, second = desk("desk.one"), desk("admin.staff")
    first.locator(".finish").first.click()
    expect(visitor.locator("#status")).to_have_text("Closed", timeout=8000)
    first.locator("#reset-numbering").click()
    expect(first.locator("#confirm-reset")).to_be_enabled()
    second.locator("#issue").click()
    expect(second.locator("#number")).to_have_text("2")
    expect(first.locator("#confirm-reset")).to_be_disabled(timeout=8000)
    first.keyboard.press("Escape")
    expect(first.locator(".waiting .count")).to_have_text("1")
    first.locator(".call").first.click()
    first.locator(".finish").first.click()
    first.locator("#reset-numbering").click()
    first.locator("#confirm-reset").click()
    expect(first.locator("#reset-success")).to_be_visible()
    expect(other.locator("#status")).to_have_text("Go to West (Counter 1)")
    first.locator("#issue").click()
    expect(first.locator("#number")).to_have_text("1")
    assert not errors, errors


def run():
    password = secrets.token_urlsafe()
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(os.environ, {"YOUR_TURN_SUPER_ADMIN_PASSWORD": password}),
    ):
        root = Path(tmp)
        with patch.dict(os.environ, {"YOUR_TURN_SUPER_ADMIN_PASSWORD": password}, clear=True):
            tokens = seed(root / "old", password)
            migrate(root / "old", root / "new")
        tls, args = temporary_https(root)
        server = make_server(
            "127.0.0.1", 0, create_app(data_dir=root / "new"), threaded=True, ssl_context=tls
        )
        worker = Thread(target=server.serve_forever)
        worker.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="chrome", args=args)
                check(browser, f"https://127.0.0.1:{server.server_port}", password, tokens)
                browser.close()
        finally:
            server.shutdown()
            worker.join()
            server.server_close()
    print("Converted clinics and concurrent desks passed.")


if __name__ == "__main__":
    run()
