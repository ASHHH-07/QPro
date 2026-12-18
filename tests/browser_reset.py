"""Exercise the daily numbering reset on a disposable queue."""

from playwright.sync_api import expect

from .browser_smoke import observe_audio, run_browser_check, verify_call


def check_reset(browser, origin, password):
    context = browser.new_context(locale="en-IN")
    desk = context.new_page()
    desk.goto(origin + "/staff")
    desk.get_by_label("Username").fill("staff")
    desk.get_by_label("Password").fill(password)
    desk.get_by_role("button", name="Sign in").click()
    expect(desk.locator("[data-refresh], #reset-queue, #refresh-dialog")).to_have_count(0)
    reset = desk.locator("#reset-numbering")
    dialog = desk.locator("#reset-dialog")
    confirm = dialog.locator("#confirm-reset")
    next_number = desk.locator("#next-number")
    expect(next_number).to_have_text("1")
    reset.click()
    expect(dialog.locator("#reset-description")).to_contain_text("The next ticket will be 1.")
    expect(dialog.locator("#cancel-reset")).to_be_focused()
    desk.keyboard.press("Enter")
    expect(dialog).not_to_be_visible()
    expect(next_number).to_have_text("1")
    desk.locator("#add-counter").click()
    desk.locator("#counter-name").fill("North")
    desk.locator("#counter-category").select_option("Homeo")
    desk.locator("#save-counter").click()
    counter = desk.locator("article").last
    expect(counter).to_have_accessible_name("North Counter 3")
    other = context.new_page()
    other.goto(origin + "/staff")
    other.locator("#reset-numbering").click()
    board = browser.new_page(locale="en-IN")
    observe_audio(board)
    board.goto(origin + "/board")
    board.locator("#sound").click()

    reset.click()
    confirm.click()
    expect(next_number).to_have_text("1")
    expect(desk.locator("#reset-success")).to_be_visible()
    expect(other.locator("#confirm-reset")).to_be_disabled(timeout=8000)
    other.keyboard.press("Escape")
    other.close()
    desk.reload()
    expect(next_number).to_have_text("1")
    expect(counter).to_have_accessible_name("North Counter 3")
    expect(counter.locator(".category-tag")).to_have_text("Homeo")

    def issue():
        desk.locator("#issue-category").select_option("Homeo")
        desk.locator("#issue").click()
        expect(desk.locator("#receipt")).to_be_visible()
        expect(desk.locator("#number")).to_have_text("1")
        link = desk.locator("#link").input_value()
        assert link.startswith(origin + "/ticket#")
        desk.keyboard.press("Escape")
        expect(next_number).to_have_text("2")
        return link

    link = issue()
    visitor = browser.new_page()
    visitor.goto(link)
    expect(visitor.locator("#ticket-number")).to_have_text("Ticket 1")
    reset.click()
    expect(confirm).to_be_disabled()
    expect(dialog.get_by_role("alert")).to_be_visible()
    desk.keyboard.press("Escape")
    counter.locator(".call").click()
    expect(board.locator(".calls")).to_contain_text("Ticket 1", timeout=8000)
    expect(visitor.locator("#status")).to_contain_text("North", timeout=8000)
    verify_call(board, "en", [0, 2, 13, 4])
    reset.click()
    expect(confirm).to_be_disabled()
    desk.keyboard.press("Escape")
    # Leave the display on the old call through the reset.
    board.context.set_offline(True)
    board.evaluate("window.played = []")
    counter.locator(".finish").click()
    expect(counter.locator(".free")).to_be_visible()
    desk.set_viewport_size({"width": 360, "height": 740})
    reset.click()
    expect(confirm).to_be_enabled()
    assert desk.evaluate("document.documentElement.scrollWidth <= innerWidth")
    confirm.click()
    expect(next_number).to_have_text("1")
    assert issue() != link
    counter.locator(".call").click()
    expect(counter.locator(".active")).to_contain_text("Ticket 1")
    board.context.set_offline(False)
    verify_call(board, "en", [0, 2, 13, 4])
    expect(visitor.locator("#status")).to_have_text("Closed")


if __name__ == "__main__":
    run_browser_check(check_reset, https=True)
