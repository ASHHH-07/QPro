"""Optional end-to-end check. Run from the repository root with python -m tests.browser_smoke."""

import base64
import hashlib
import io
import json
import secrets
import tempfile
import threading
import time
from itertools import pairwise
from pathlib import Path

import zxingcpp
from cryptography.hazmat.primitives import serialization
from PIL import Image
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import generate_adhoc_ssl_pair, make_server

from your_turn import create_app


def observe_audio(board):
    # Observe real playback scheduling and completion, with no replacement audio.
    board.add_init_script("""
        window.played = [];
        const start = AudioBufferSourceNode.prototype.start;
        AudioBufferSourceNode.prototype.start = function(when, offset, duration) {
            const clip = {when, offset, duration, ended: false};
            this.addEventListener("ended", () => { clip.ended = true; });
            window.played.push(clip);
            return start.apply(this, arguments);
        };
    """)


def verify_call(board, language, clips):
    assets = Path(__file__).parents[1] / "your_turn" / "static" / "audio"
    offsets = json.loads((assets / f"{language}.json").read_text())
    deadline = time.monotonic() + 14
    while time.monotonic() < deadline:
        played = board.evaluate("window.played")
        if len(played) >= len(clips) and all(clip["ended"] for clip in played):
            break
        board.wait_for_timeout(100)
    else:
        raise AssertionError(f"Audio did not complete in {language}")
    assert [clip["offset"] for clip in played] == [offsets[index] for index in clips]
    for first, second in pairwise(played):
        assert first["when"] + first["duration"] <= second["when"]


def check_desk_reset(desk):
    expect(desk.locator("[data-refresh], #reset-queue, #refresh-dialog")).to_have_count(0)
    button = desk.locator("#reset-numbering")
    dialog = desk.get_by_role("dialog", name="Reset ticket numbers?")
    button.click()
    cancel = dialog.get_by_role("button", name="Cancel")
    expect(cancel).to_be_focused()
    cancel.click()
    expect(button).to_be_focused()
    expect(desk.locator("#connection")).to_be_empty()
    button.press("Enter")
    expect(dialog).to_be_visible()
    desk.keyboard.press("Escape")
    expect(button).to_be_focused()


def check_ticket_accessibility(page):
    region = page.get_by_role("status").filter(has_text="Go to Counter 2")
    expect(region).to_have_attribute("aria-atomic", "true")
    expect(region).to_have_attribute("aria-live", "polite")
    tree = region.aria_snapshot()
    assert "Ticket 1" in tree and "Go to Counter 2" in tree
    page.keyboard.press("Tab")
    expect(page.locator("#language")).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(page.locator("html")).to_have_attribute("lang", "hi")
    expect(page.locator("#status")).to_have_text("काउंटर 2 पर जाएँ")
    page.keyboard.press("Tab")
    button = page.get_by_role("button", name="स्थिति अपडेट करें")
    expect(button).to_be_focused()
    assert button.evaluate("button => getComputedStyle(button).outlineStyle !== 'none'")
    with page.expect_response("**/api/ticket"):
        page.keyboard.press("Enter")
    expect(page.locator("#connection")).to_have_text("अपडेट हो गया।")
    expect(button).to_be_focused()
    page.reload()
    expect(page.locator("#status")).to_have_text("काउंटर 2 पर जाएँ")
    page.locator("#language").select_option("en")


def check_simultaneous_audio(board):
    # Return a fixed snapshot for several polls. Call order differs from
    # counter order and includes a zero inside a multi-digit ticket number.
    board.evaluate("window.played = []")
    calls = [
        {"number": 24, "counter": 2},
        {"number": 105, "counter": 1},
    ]
    board.get_by_role("button", name="Enable sound").click()
    board.route("**/api/display", lambda route: route.fulfill(json={"calls": calls}))
    board.get_by_role("button", name="Refresh").click()
    expect(board.locator(".calls")).to_contain_text("Ticket 105")
    verify_call(board, "en", [0, 3, 5, 12, 0, 2, 1, 6, 11])
    board.get_by_role("button", name="Mute sound").click()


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
    observe_audio(board)
    desk.goto(origin + "/staff")
    desk.locator("#language").select_option("hi")
    expect(desk.get_by_role("heading", name="कर्मचारी लॉगिन")).to_be_visible()
    desk.get_by_label("यूज़रनेम").fill("staff")
    desk.get_by_label("पासवर्ड").fill(password)
    desk.get_by_role("button", name="लॉगिन करें").click()
    expect(desk.get_by_role("heading", name="स्वागत कक्ष")).to_be_visible()
    desk.locator("#language").select_option("en")
    board.goto(origin + desk.locator('a[href^="/display#"]').get_attribute("href"))
    expect(board.locator("#live")).to_have_text("Live")
    expect(board.get_by_text("No active calls")).to_be_visible()
    board.get_by_role("button", name="Enable sound").click()
    check_desk_reset(desk)
    other = context.new_page()
    other.goto(origin + "/staff")
    visitors = []
    for number in (1, 2):
        desk.get_by_role("button", name="Issue ticket").click()
        dialog = desk.get_by_role("dialog")
        expect(dialog).to_be_visible()
        expect(dialog.locator("h2")).to_have_text(f"Ticket {number}")
        link = dialog.locator("input").input_value()
        qr = dialog.locator("#qr")
        result = zxingcpp.read_barcode(Image.open(io.BytesIO(qr.screenshot())))
        assert result and result.text == link, "QR did not resolve to the private link"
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
        expect(qr).to_be_hidden()
        expect(desk.locator("main")).to_be_hidden()
        desk.emulate_media(media="screen")
        dialog.get_by_text("Done").click()
        expect(desk.locator(".count")).to_have_text(str(number))
        page = browser.new_page(viewport={"width": 360, "height": 740})
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(link)
        expect(page.locator("#status")).to_have_text("Waiting")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        visitors.append(page)

    expect(other.locator(".count")).to_have_text("2")
    first_ticket, second_ticket = visitors
    second_ticket.context.set_offline(True)
    expect(second_ticket.locator("#connection")).to_contain_text("interrupted")
    second = desk.get_by_role("article", name="Counter 2")
    call_next = second.get_by_role("button", name="Call next")
    expect(call_next).to_be_enabled()
    call_next.press("Enter")
    expect(second).to_contain_text("Ticket 1")
    expect(second.get_by_role("button", name="Call next")).to_have_count(0)
    expect(second.locator(".busy")).to_be_visible()
    expect(second.get_by_role("button", name="Close ticket")).to_be_focused()
    expect(board.locator(".calls")).to_contain_text("Ticket 1")
    expect(board.locator(".calls")).to_contain_text("Counter 2")
    expect(first_ticket.locator("#status")).to_have_text("Go to Counter 2")
    check_ticket_accessibility(first_ticket)
    verify_call(board, "en", [0, 2, 12])
    with board.expect_response("**/api/display"):
        board.get_by_role("button", name="Refresh").click()
    assert board.evaluate("played.length") == 3
    board.reload()
    board.get_by_role("button", name="Enable sound").click()
    board.locator("#language").select_option("hi")
    expect(board.locator(".calls")).to_contain_text("काउंटर 2")
    with board.expect_response("**/api/display"):
        board.get_by_role("button", name="अपडेट करें").click()
    assert board.evaluate("played.length") == 0

    first = desk.get_by_role("article", name="Counter 1")
    first.get_by_text("Call next").click()
    expect(board.locator(".calls > div")).to_have_count(2)
    expect(board.locator(".calls")).to_contain_text("टिकट 2")
    expect(second_ticket.locator("#status")).to_have_text("Waiting")
    second_ticket.context.set_offline(False)
    expect(second_ticket.locator("#status")).to_have_text(
        "Go to Counter 1", timeout=2500
    )
    expect(second_ticket.locator("#live")).to_have_text("Live")
    verify_call(board, "hi", [0, 3, 11])
    board.get_by_role("button", name="आवाज़ बंद करें").click()
    expect(board.locator(".calls > div")).to_have_count(2)
    board.locator("#language").select_option("en")
    # Headless Chrome treats every tab as visible. Drive its visibility event.
    first_ticket.evaluate("""() => {
        Object.defineProperty(document, "hidden", {value:true, configurable:true});
        document.dispatchEvent(new Event("visibilitychange"));
    }""")
    second.get_by_text("Close ticket").click()
    expect(second).to_contain_text("Available")
    expect(board.locator(".calls > div")).to_have_count(1)
    first.get_by_text("Close ticket").click()
    expect(board.get_by_text("No active calls")).to_be_visible()
    expect(first_ticket.locator("#status")).to_have_text("Go to Counter 2")
    first_ticket.evaluate("""() => {
        delete document.hidden;
        document.dispatchEvent(new Event("visibilitychange"));
    }""")
    expect(first_ticket.locator("#status")).to_have_text("Closed", timeout=2500)
    expect(second_ticket.locator("#status")).to_have_text("Closed")
    expect(other.locator(".counter .free:visible")).to_have_count(2)
    for action in desk.locator(".call").all():
        expect(action).to_be_disabled()
    # A failed poll can occur even while the device is online. The visible
    # snapshot should survive and unchanged recovery must not announce again.
    first_ticket.evaluate("""() => {
        window.changes = 0;
        new MutationObserver(() => window.changes++).observe(
            document.querySelector("#ticket-update"), {subtree:true, childList:true, characterData:true});
    }""")
    first_ticket.route(
        "**/api/ticket", lambda route: route.fulfill(status=503), times=1
    )
    first_ticket.get_by_role("button", name="Refresh status").click()
    expect(first_ticket.locator("#connection")).to_contain_text("interrupted")
    expect(first_ticket.locator("#status")).to_have_text("Closed")
    expect(first_ticket.locator("#live")).to_have_text("Live", timeout=7000)
    assert first_ticket.evaluate("window.changes") == 0
    check_simultaneous_audio(board)
    desk.get_by_text("Sign out").click()
    expect(desk.get_by_role("heading", name="Staff sign-in")).to_be_visible()
    assert not errors, errors


def temporary_https(directory):
    # Trust only this run's temporary key in the isolated test browser.
    cert, key = generate_adhoc_ssl_pair()
    pem = serialization.Encoding.PEM
    certificate = Path(directory) / "server.crt"
    private = Path(directory) / "server.key"
    certificate.write_bytes(cert.public_bytes(pem))
    private.write_bytes(key.private_bytes(
        pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ))
    public = key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    pin = base64.b64encode(hashlib.sha256(public).digest()).decode()
    return (str(certificate), str(private)), ["--ignore-certificate-errors-spki-list=" + pin]


def run_browser_check(check, *, https=False, platform=False):
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
        password = secrets.token_urlsafe()
        app = create_app(
            {
                "DATABASE": Path(directory) / "smoke.sqlite3",
                "SECRET_KEY": secrets.token_hex(),
                "STAFF_PASSWORD": secrets.token_urlsafe() if platform else password,
                "SUPER_ADMIN_PASSWORD": password if platform else secrets.token_urlsafe(),
            }
        )
        result = app.test_cli_runner().invoke(args=["init-db"])
        assert result.exit_code == 0, result.output
        tls, args = temporary_https(directory) if https else (None, [])
        server = make_server("127.0.0.1", 0, app, threaded=True, ssl_context=tls)
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        try:
            browser = playwright.chromium.launch(channel="chrome", args=args)
            scheme = "https" if https else "http"
            check(browser, f"{scheme}://127.0.0.1:{server.server_port}", password)
            browser.close()
        finally:
            server.shutdown()
            worker.join()
            server.server_close()
    print(f"{check.__module__}.{check.__name__} passed.")


if __name__ == "__main__":
    run_browser_check(exercise)
