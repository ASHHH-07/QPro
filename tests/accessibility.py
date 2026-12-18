"""Optional Chrome, axe and virtual screen reader checks. See TECHNICAL_GUIDE.md."""

import sys
from pathlib import Path

from playwright.sync_api import expect

from .browser_smoke import run_browser_check

PACKAGES = Path(sys.prefix) / "a11y" / "node_modules"


def audit(page, state):
    if not page.evaluate("!!window.axe"):
        page.evaluate((PACKAGES / "axe-core/axe.min.js").read_text(encoding="utf-8"))
    violations = page.evaluate("""async () => (await axe.run()).violations.map(
        rule => [rule.id, rule.nodes.map(node => node.target)])""")
    assert not violations, (state, violations)


def check_accessibility(browser, origin, password):
    context = browser.new_context()
    reader = PACKAGES / "@guidepup/virtual-screen-reader/lib/esm/index.browser.js"
    context.route(
        "**/static/screen-reader.js",
        lambda route: route.fulfill(path=str(reader), content_type="text/javascript"),
    )
    desk = context.new_page()
    desk.goto(origin + "/staff")
    audit(desk, "login")
    desk.get_by_label("Username").fill("staff")
    desk.get_by_label("Password").fill(password)
    desk.get_by_role("button", name="Sign in").click()
    expect(desk.locator("#live")).to_have_text("Live")
    audit(desk, "empty desk")
    desk.locator("#reset-queue").click()
    audit(desk, "close active queue confirmation")
    desk.keyboard.press("Escape")
    desk.locator("#reset-numbering").click()
    expect(desk.locator("#cancel-reset")).to_be_focused()
    audit(desk, "reset ticket numbers")
    desk.keyboard.press("Escape")
    expect(desk.locator("#reset-numbering")).to_be_focused()
    desk.locator("#add-counter").click()
    audit(desk, "add counter")
    desk.keyboard.press("Escape")
    desk.locator('[data-manage="delete"]').first.click()
    audit(desk, "delete counter")
    desk.keyboard.press("Escape")
    desk.locator("#issue").click()
    expect(desk.locator("#receipt")).to_be_visible()
    audit(desk, "receipt")
    page = context.new_page()
    page.goto(desk.locator("#link").input_value())
    desk.keyboard.press("Escape")
    expect(desk.locator("#issue")).to_be_focused()
    expect(page.locator("#status")).to_have_text("Waiting")
    audit(page, "waiting")
    page.evaluate("""async () => {
        window.reader = (await import('/static/screen-reader.js')).virtual;
        await reader.start({container: document.body});
    }""")
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    desk.locator(".call").last.click()
    expect(page.locator("#status")).to_have_text("Go to Counter 2", timeout=8000)
    audit(page, "called")
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("ArrowDown")
    expect(page.locator("html")).to_have_attribute("lang", "hi")
    audit(page, "called Hindi")
    board = context.new_page()
    board.goto(origin + "/board")
    audit(board, "board")
    board.locator("#language").select_option("hi")
    audit(board, "board Hindi")
    audit(desk, "active desk")
    desk.locator("#language").select_option("hi")
    audit(desk, "active desk Hindi")
    desk.locator(".finish").last.click()
    expect(page.locator("#status")).to_have_text("बंद", timeout=8000)
    audit(page, "closed Hindi")
    phrases = page.evaluate("reader.spokenPhraseLog()")
    page.evaluate("reader.stop()")
    announcements = [line for line in phrases if line.startswith("polite:")]
    assert len(announcements) == 3, announcements
    assert "Ticket 1. Go to Counter 2" in announcements[0]
    assert "टिकट 1. काउंटर 2 पर जाएँ" in announcements[1]
    assert "टिकट 1. बंद" in announcements[2]


if __name__ == "__main__":
    run_browser_check(check_accessibility)
