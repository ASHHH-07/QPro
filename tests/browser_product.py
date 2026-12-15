"""Disposable end-to-end product review on HTTPS with a mobile visitor."""

from playwright.sync_api import expect

from .accessibility import PACKAGES, audit
from .browser_smoke import run_browser_check


def check_product(browser, origin, password):
    errors = []

    def page(width):
        view = browser.new_page(locale="en-IN", viewport={"width": width, "height": 900})
        view.on("pageerror", lambda exc: errors.append(str(exc)))
        return view

    def review(view, label):
        if (PACKAGES / "axe-core/axe.min.js").is_file():
            audit(view, label)
        assert view.evaluate("document.documentElement.scrollWidth <= innerWidth"), label

    def sign_in(view, organization, username):
        view.goto(origin + "/login")
        view.locator("#organization").fill(organization)
        view.locator("#username").fill(username)
        view.locator("#password").fill(password)
        view.get_by_role("button", name="Sign in").click()

    root = page(1360)
    sign_in(root, "platform", "superadmin")
    root.goto(origin + "/business")
    review(root, "Business")
    root.goto(origin + "/platform")
    root.locator("#name").fill("North Point")
    root.locator("#code").fill("northpoint")
    root.get_by_role("button", name="Create organization").click()
    code = root.locator("#invite").input_value()

    admin = page(1280)
    admin.goto(origin + "/activate")
    admin.locator("#invite").fill(code)
    admin.locator("#password").fill(password)
    admin.locator("#confirm").fill(password)
    admin.get_by_role("button", name="Activate account").click()
    expect(admin.locator("#username")).to_be_visible()
    sign_in(admin, "northpoint", "admin")
    admin.get_by_role("link", name="Workspace", exact=True).click()
    review(admin, "Workspace")
    admin.locator("[name=prefix]").fill("Q-")
    admin.locator("[name=self_service]").check()
    admin.locator("[name=announcement]").fill("Have your ticket ready")
    admin.get_by_role("button", name="Save workspace").click()
    expect(admin.locator("img.setup-qr")).to_be_visible()
    join = admin.locator('a[href*="/join/"]').get_attribute("href")
    visitor = page(360)
    visitor.goto(join)
    review(visitor, "Check-in")
    visitor.get_by_role("button", name="Get my ticket").click()
    expect(visitor.locator("#ticket-number")).to_have_text("Ticket Q-1")
    expect(visitor.locator("#estimate")).to_contain_text("0")
    admin.goto(origin + "/staff")
    expect(admin.locator("#live")).to_have_text("Live")
    board = page(1024)
    board.goto(origin + admin.get_by_role("link", name="Room display").get_attribute("href"))
    expect(board.locator("#announcement")).to_contain_text("Have your ticket ready")
    admin.locator(".call").first.click()
    expect(board.locator(".calls")).to_contain_text("Q-1", timeout=9000)
    # Skip the empty snapshot between two assignments of the same ticket.
    board.context.set_offline(True)
    admin.get_by_role("button", name="Recall", exact=True).click()
    admin.on("dialog", lambda d: d.accept())
    admin.get_by_role("button", name="Mark missed").click()
    expect(visitor.locator("#status")).to_have_text("Missed call", timeout=9000)
    admin.get_by_role("button", name="Return Q-1 to queue").click()
    expect(visitor.locator("#status")).to_have_text("Waiting", timeout=9000)
    admin.locator(".call").last.click()
    expect(visitor.locator("#status")).to_have_text("Go to Counter 2", timeout=9000)
    board.context.set_offline(False)
    expect(board.locator(".calls")).to_contain_text("Counter 2", timeout=9000)
    admin.locator(".finish").last.click()
    expect(visitor.locator("#rating")).to_be_visible(timeout=9000)
    visitor.locator("#score").select_option("5")
    visitor.get_by_role("button", name="Submit rating").click()
    expect(visitor.locator("#visitor-result")).to_contain_text("Thank you")
    admin.get_by_role("link", name="Reports").click()
    expect(admin.locator(".metrics strong").last).to_have_text("5")
    review(admin, "Reports")
    for path in ("reports", "workspace", "billing", "security"):
        admin.set_viewport_size({"width": 375, "height": 800})
        admin.goto(origin + "/" + path)
        review(admin, path + " mobile")
    assert not errors, errors


if __name__ == "__main__":
    run_browser_check(check_product, https=True, platform=True)
