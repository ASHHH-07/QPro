"""End-to-end account setup, separate desks and private displays over HTTPS."""

from playwright.sync_api import expect

from .accessibility import PACKAGES, audit
from .browser_smoke import run_browser_check


def check_workspaces(browser, origin, password):
    errors = []

    def new_page():
        page = browser.new_page(locale="en-IN", viewport={"width": 380, "height": 800})
        page.on("pageerror", lambda error: errors.append(str(error)))
        return page

    def review(page, title):
        if (PACKAGES / "axe-core/axe.min.js").is_file():
            audit(page, title)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), title

    def sign_in(page, org, username):
        page.goto(origin + "/login")
        page.locator("#organization").fill(org)
        page.locator("#username").fill(username)
        page.locator("#password").fill(password)
        page.get_by_role("button", name="Sign in").click()

    def activate(code, org, username):
        desk = new_page()
        desk.goto(origin + "/activate")
        review(desk, "activate")
        desk.locator("#invite").fill(code)
        desk.locator("#password").fill(password)
        desk.locator("#confirm").fill(password)
        desk.get_by_role("button", name="Activate account").click()
        expect(desk.locator("#username")).to_be_visible()
        sign_in(desk, org, username)
        expect(desk.locator("#live")).to_have_text("Live")
        return desk

    platform = new_page()
    sign_in(platform, "platform", "superadmin")
    expect(platform.locator("h1")).to_have_text("Organizations")
    review(platform, "platform")
    platform.set_viewport_size({"width": 1280, "height": 900})
    admins = []
    for slug in ("north", "south"):
        platform.locator("#name").fill(slug.title() + " Clinic")
        platform.locator("#code").fill(slug)
        platform.get_by_role("button", name="Create organization").click()
        review(platform, "invitation")
        code = platform.locator("#invite").input_value()
        platform.get_by_role("link", name="Done").click()
        admin = activate(code, slug, "admin")
        admins.append(admin)
    north, south = admins
    north.get_by_role("link", name="Team").click()
    review(north, "team")
    north.locator("#username").fill("desk1")
    north.get_by_role("button", name="Create invitation").click()
    desk = activate(north.locator("#invite").input_value(), "north", "desk1")
    expect(desk.get_by_role("link", name="Team")).to_have_count(0)
    board = new_page()
    board.goto(origin + desk.get_by_role("link", name="Room display").get_attribute("href"))
    expect(board.locator(".eyebrow")).to_have_text("North Clinic")
    for page in (desk, south):
        page.locator("#issue").click()
        expect(page.locator("#number")).to_have_text("1")
        link = page.locator("#link").input_value()
        page.keyboard.press("Escape")
        visitor = new_page()
        visitor.goto(link)
        expect(visitor.locator("#status")).to_have_text("Waiting")
        expect(visitor.locator("#ticket-organization")).to_have_text(
            "North Clinic" if page == desk else "South Clinic"
        )
    desk.locator(".call").first.click()
    expect(board.locator(".calls")).to_contain_text("Ticket 1", timeout=8000)
    expect(visitor.locator("#status")).to_have_text("Waiting")
    north.get_by_role("link", name="Done").click()
    north.locator("article summary").click()
    north.locator("article input[name=confirm]").fill("desk1")
    north.get_by_role("button", name="Disable access").click()
    expect(desk.locator("#session-ended")).to_be_visible(timeout=10000)
    expect(desk.locator(".desk")).to_have_count(0)
    desk.locator("#session-ended a").click()
    expect(desk.locator("#username")).to_be_visible()
    platform.reload()
    platform.locator("summary", has_text="Manage south").click()
    platform.locator("#confirm-south").fill("south")
    platform.get_by_role("button", name="Suspend access").click()
    expect(visitor.locator("#status")).to_have_text("Ticket unavailable", timeout=8000)
    expect(south.locator("#session-ended")).to_be_visible(timeout=10000)
    expect(south.locator(".desk")).to_have_count(0)
    expect(board.locator(".calls")).to_contain_text("Ticket 1")
    assert not errors, errors


if __name__ == "__main__":
    run_browser_check(check_workspaces, https=True, platform=True)
