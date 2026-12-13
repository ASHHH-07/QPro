"""Optional end-to-end check. Run from the repository root with python -m tests.browser_smoke."""

import secrets
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from your_turn import create_app


def exercise(browser, origin, password):
    context = browser.new_context()
    # Capture the copy action without replacing the operator's system clipboard.
    context.add_init_script(
        "if (navigator.clipboard) navigator.clipboard.writeText = async value => { window.copied = value; }"
    )
    errors = []
    context.on("weberror", lambda error: errors.append(str(error.error)))
    desk = context.new_page()
    board = context.new_page()
    board.goto(origin + "/board")
    expect(board.get_by_text("No active calls")).to_be_visible()
    desk.goto(origin + "/staff")
    desk.get_by_label("Username").fill("staff")
    desk.get_by_label("Password").fill(password)
    desk.get_by_role("button", name="Sign in").click()
    visitors = []
    for number in (1, 2):
        desk.get_by_role("button", name="Issue ticket").click()
        dialog = desk.get_by_role("dialog")
        expect(dialog).to_be_visible()
        expect(dialog.locator("h2")).to_have_text(f"Ticket {number}")
        link = dialog.locator("input").input_value()
        if number == 2:
            desk.evaluate(
                "() => { navigator.clipboard.writeText = async () => { throw new Error('denied'); }; }"
            )
        dialog.get_by_role("button", name="Copy").click()
        if number == 1:
            expect(dialog.get_by_role("status")).to_contain_text("Link copied")
            assert desk.evaluate("window.copied") == link
        else:
            expect(dialog.get_by_role("status")).to_contain_text("Link selected")
            assert desk.evaluate("window.getSelection().toString()") == link
        desk.emulate_media(media="print")
        expect(dialog.locator("h2")).to_be_visible()
        expect(dialog.locator("input")).to_be_hidden()
        expect(desk.locator("main")).to_be_hidden()
        desk.emulate_media(media="screen")
        dialog.get_by_text("Done").click()
        expect(desk.locator(".count")).to_have_text(str(number))
        page = browser.new_page(viewport={"width": 360, "height": 740})
        page.goto(link)
        expect(page.locator("#status")).to_have_text("Waiting")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        visitors.append(page)

    second = desk.get_by_role("article").filter(has_text="Counter 2")
    second.get_by_text("Call next").click()
    expect(second).to_contain_text("Ticket 1")
    board.get_by_role("button", name="Refresh").click()
    expect(board.locator(".calls")).to_contain_text("Ticket 1")
    expect(board.locator(".calls")).to_contain_text("Counter 2")
    for page in visitors:
        page.get_by_text("Refresh status").click()
        page.wait_for_load_state()
    expect(visitors[0].locator("#status")).to_have_text("Go to Counter 2")
    expect(visitors[1].locator("#status")).to_have_text("Waiting")
    second.get_by_text("Close ticket").click()
    expect(second).to_contain_text("Available")
    board.reload()
    expect(board.get_by_text("No active calls")).to_be_visible()
    visitors[0].reload()
    expect(visitors[0].locator("#status")).to_have_text("Closed")
    desk.get_by_text("Sign out").click()
    expect(desk.get_by_role("heading", name="Staff sign-in")).to_be_visible()
    assert not errors, errors


def main():
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        password = secrets.token_urlsafe()
        app = create_app(
            {
                "DATABASE": Path(directory) / "smoke.sqlite3",
                "SECRET_KEY": secrets.token_hex(),
                "STAFF_PASSWORD": password,
            }
        )
        result = app.test_cli_runner().invoke(args=["init-db"])
        assert result.exit_code == 0, result.output
        server = make_server("127.0.0.1", 0, app)
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        try:
            browser = playwright.chromium.launch(channel="chrome")
            exercise(browser, f"http://127.0.0.1:{server.server_port}", password)
            browser.close()
        finally:
            server.shutdown()
            worker.join()
            server.server_close()
    print("Browser workflow passed.")


if __name__ == "__main__":
    main()
