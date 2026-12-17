"""Check sample playback and cancellation without a desk or queue session."""

from playwright.sync_api import expect

from .accessibility import PACKAGES, audit
from .browser_smoke import observe_audio, run_browser_check, verify_call


def check_preview(browser, origin, password):
    page = browser.new_page(locale="en-IN", viewport={"width": 360, "height": 760})
    observe_audio(page)
    errors = []
    requests = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("request", lambda req: requests.append((req.method, req.url)))
    page.goto(origin + "/announcements")
    form = page.locator("#announcement-preview")
    play = form.get_by_role("button")
    ticket = form.locator('[name="ticket"]')
    counter = form.locator('[name="counter"]')
    expect(play).to_be_enabled()
    assert not page.evaluate("window.played.length")
    if (PACKAGES / "axe-core/axe.min.js").is_file():
        audit(page, "Announcement preview")
    ticket.fill("0")
    play.click()
    assert not page.evaluate("window.played.length")
    ticket.fill("24")
    play.click()
    expect(play).to_have_text("Stop")
    verify_call(page, "en", [0, 3, 5, 12])
    expect(play).to_have_text("Play sample")
    times = page.evaluate("played.map(p => [p.when, p.duration])")
    assert times[0][0] >= 0.55
    assert times[3][0] - sum(times[2]) >= 0.3
    play.click()
    play.click()
    expect(ticket).to_be_enabled()
    play.click()
    page.locator("#language").select_option("hi")
    expect(play).to_have_text("नमूना सुनें")
    expect(ticket).to_be_enabled()
    page.evaluate("played = []")
    ticket.fill("105")
    counter.fill("13")
    play.click()
    verify_call(page, "hi", [0, 2, 1, 6, 13, 2, 4, 14])
    expect(ticket).to_be_enabled()
    for lang in page.locator("#language option").evaluate_all(
        "opts => opts.map(o=>o.value).filter(Boolean)"
    ):
        page.locator("#language").select_option(lang)
        expect(page.locator("html")).to_have_attribute("lang", lang)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), lang
    assert not errors, errors
    assert all(
        method == "GET" and url.startswith(origin + "/") and "/api/" not in url
        for method, url in requests
    )


if __name__ == "__main__":
    run_browser_check(check_preview, https=True)
