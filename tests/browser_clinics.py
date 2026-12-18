"""Exercise owner setup, independent boards and phone links on disposable HTTPS."""

import os
import secrets
from unittest.mock import patch

from playwright.sync_api import expect

from .browser_smoke import run_browser_check


def sign_in(page, origin, username, password):
    page.goto(origin + "/login")
    page.locator("#username").fill(username)
    page.locator("#password").fill(password)
    page.get_by_role("button", name="Sign in").click()


def check_clinics(browser, origin, password):
    mobile = {"width": 360, "height": 740}
    owner = browser.new_page(viewport=mobile)
    sign_in(owner, origin, "owner", os.environ["YOUR_TURN_OWNER_PASSWORD"])
    owner.get_by_text("Add clinic", exact=True).click()
    owner.get_by_label("Clinic name", exact=True).fill("Second clinic")
    owner.get_by_role("button", name="Create clinic").click()
    owner.get_by_text("Add staff to Second clinic").click()
    section = owner.locator(".clinic").last
    other_password = secrets.token_urlsafe()
    section.get_by_label("Username").fill("second")
    section.get_by_label("New password").fill(other_password)
    section.get_by_label("Confirm password").fill(other_password)
    assert owner.evaluate("document.documentElement.scrollWidth <= innerWidth")
    section.get_by_role("button", name="Create account").click()
    expect(owner.get_by_role("alert")).to_contain_text("second added")
    path = section.get_by_role("link").get_attribute("href")
    assert path.startswith("/board/")
    desk = browser.new_page(viewport=mobile)
    sign_in(desk, origin, "second", other_password)
    expect(desk.locator(".heading .identity")).to_contain_text("Second clinic")
    expect(desk.get_by_role("link", name="Room display")).to_have_attribute("href", path)
    desk.locator("#issue").click()
    expect(desk.locator("#receipt")).to_be_visible()
    link = desk.locator("#link").input_value()
    assert link.startswith(origin + path.replace("/board/", "/ticket/") + "#")
    desk.keyboard.press("Escape")
    page = browser.new_page(viewport=mobile)
    page.goto(origin + "/ticket")
    page.locator("#private-link").fill(link)
    page.locator("#open-ticket button").click()
    expect(page.locator("#status")).to_have_text("Waiting")
    expect(page.locator("#notify")).to_have_text("Notify me when it's my turn", timeout=10000)
    board = browser.new_page()
    board.goto(origin + path)
    desk.locator(".call").last.click()
    expect(board.locator(".calls")).to_contain_text("Ticket 1", timeout=10000)
    expect(page.locator("#status")).to_have_text("Go to Counter 2", timeout=10000)
    board.goto(origin + "/board")
    expect(board.locator(".calls")).to_be_empty()
    first = browser.new_page()
    sign_in(first, origin, "staff", password)
    expect(first.locator("#live")).to_have_text("Live")
    expect(first.locator(".waiting .count")).to_have_text("0")
    expect(first.locator(".counter .free:visible")).to_have_count(2)
    section.get_by_text("Manage second").click()
    section.get_by_role("button", name="Disable account").click()
    expect(desk.locator("#username")).to_be_visible(timeout=10000)


if __name__ == "__main__":
    with patch.dict(os.environ, YOUR_TURN_OWNER_PASSWORD=secrets.token_urlsafe()):
        run_browser_check(check_clinics, https=True)
