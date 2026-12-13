"""Category routing, language detection, translations and spoken calls over HTTPS."""

import json
from pathlib import Path

from playwright.sync_api import expect

from .browser_smoke import observe_audio, run_browser_check, verify_call


def choose(page, code):
    page.locator("#language").select_option(code)
    expect(page.locator("html")).to_have_attribute("lang", code or "ml")


def check_categories(browser, origin, password):
    context = browser.new_context(locale="ml-IN")
    desk = context.new_page()
    desk.goto(origin + "/staff")
    expect(desk.locator("html")).to_have_attribute("lang", "ml")
    expect(desk.locator(".brand")).to_contain_text("QPro")
    manifest = desk.evaluate("async () => (await fetch('/static/ticket.webmanifest')).json()")
    assert manifest["name"] == manifest["short_name"] == "QPro"
    choose(desk, "ta")
    desk.locator("#username").fill("staff")
    desk.locator("#password").fill(password)
    desk.locator("form button").click()
    expect(desk.locator("#live")).to_be_visible()
    expect(desk.locator("html")).to_have_attribute("lang", "ta")
    choose(desk, "")
    desk.reload()
    expect(desk.locator("html")).to_have_attribute("lang", "ml")
    choose(desk, "en")
    categories = desk.locator("#issue-category")
    expect(categories.locator("option")).to_have_text(["Normal"])
    second = desk.locator("article").nth(1)
    second.locator('[data-manage="rename"]').click()
    desk.locator("#counter-category").select_option("Homeo")
    desk.locator("#save-counter").click()
    expect(categories.locator("option")).to_have_text(["Select category", "Normal", "Homeo"])
    expect(desk.locator("#issue")).to_be_disabled()
    desk.locator("#add-counter").click()
    desk.locator("#counter-category").select_option("")
    desk.locator("#category-name").fill("Physio")
    desk.locator("#save-counter").click()
    expect(categories.locator("option")).to_have_count(4)
    desk.locator("article").last.locator('[data-manage="delete"]').click()
    desk.locator("#save-counter").click()
    expect(categories.locator("option")).to_have_count(3)

    def issue(label):
        categories.select_option(label)
        desk.locator("#issue").click()
        expect(desk.locator("#receipt-category")).to_have_text(label)
        result = desk.locator("#link").input_value()
        desk.keyboard.press("Escape")
        return result

    normal = issue("Normal")
    expect(second.locator(".call")).to_be_disabled()
    homeo = issue("Homeo")
    expect(desk.locator(".waiting li .badge:visible")).to_have_count(2)
    expect(desk.locator("#issue")).to_be_disabled()
    visitor = browser.new_page(locale="bn-IN", viewport={"width": 360, "height": 740})
    visitor.goto(homeo)
    expect(visitor.locator("#ticket-category")).to_have_text("হোমিও")
    expect(visitor.locator("#status")).to_have_text("অপেক্ষায়")
    board = browser.new_page(locale="en-IN")
    observe_audio(board)
    board.goto(origin + "/board")
    board.locator("#sound").click()
    second.locator(".call").click()
    expect(visitor.locator("#status")).to_have_text("কাউন্টার 2 এ যান", timeout=9000)
    verify_call(board, "en", [0, 3, 12])
    board.evaluate("played = []")
    desk.locator("article").first.locator(".call").click()
    verify_call(board, "en", [0, 2, 11])
    assert "Homeo" not in board.locator("body").inner_text()
    assert "Normal" not in board.locator("body").inner_text()
    visitor.goto(normal)
    expect(visitor.locator("#status")).to_have_text("কাউন্টার 1 এ যান")
    desk.set_viewport_size({"width": 360, "height": 740})
    locales = Path(__file__).parents[1] / "your_turn/static/locales"
    reference = json.loads((locales / "hi.json").read_text(encoding="utf-8"))
    codes = sorted(path.stem for path in locales.glob("*.json"))
    assert len(codes) == 13
    for code in codes:
        labels = json.loads((locales / f"{code}.json").read_text(encoding="utf-8"))
        assert labels.keys() == reference.keys()
        choose(desk, code)
        choose(visitor, code)
        expect(desk.locator("#issue")).to_have_text(labels["Issue ticket"])
        expect(visitor.locator("#status")).to_have_text(
            labels["Go to {destination}"].format(destination=labels["Counter"] + " 1")
        )
        for page in (visitor, desk):
            assert page.title().endswith(" · QPro")
            expect(page.locator("html")).to_have_attribute("dir", "rtl" if code == "ar" else "ltr")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (code, page.title())

    # Use a fresh snapshot for each audio pack and check playback through
    # the end of the language-specific direction for counter 13.
    snapshot = {"calls": []}
    board.route("**/api/board", lambda route: route.fulfill(json=snapshot))
    for n, code in enumerate(codes, start=3):
        choose(board, code)
        board.evaluate("played = []")
        snapshot["calls"] = [{"number": n, "counter": 13}]
        board.locator("[data-refresh]").click()
        clips = [0, *(int(digit) + 1 for digit in str(n)), 13, 2, 4]
        if code in {"ml", "ta", "kn", "te", "mr", "bn", "hi"}:
            clips.append(14)
        verify_call(board, code, clips)


if __name__ == "__main__":
    run_browser_check(check_categories, https=True)
