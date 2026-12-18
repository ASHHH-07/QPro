"""Run counter management across two desks, an audible board and a phone-sized page."""

from playwright.sync_api import expect

from .browser_smoke import observe_audio, run_browser_check, verify_call


def check_counters(browser, origin, password):
    context = browser.new_context()
    desk = context.new_page()
    errors = []
    desk.on("pageerror", lambda error: errors.append(str(error)))
    desk.goto(origin + "/staff")
    desk.get_by_label("Username").fill("staff")
    desk.get_by_label("Password").fill(password)
    # Inspect the server-rendered desk before its JavaScript can attach handlers.
    desk.add_init_script("""
        document.addEventListener("readystatechange", () => {
            if (document.readyState === "interactive") {
                window.initiallyDisabled = document.querySelector("#issue")?.disabled;
            }
        });
    """)
    desk.get_by_role("button", name="Sign in").click()
    expect(desk.locator("#live")).to_have_text("Live")
    assert desk.evaluate("window.initiallyDisabled")
    expect(desk.locator("#issue")).to_be_enabled()
    other = context.new_page()
    other.goto(origin + "/staff")
    board = browser.new_page()
    observe_audio(board)
    board.goto(origin + "/board")
    board.locator("#language").select_option("hi")
    board.locator("#sound").click()

    dialog = desk.locator("#counter-editor")
    name = dialog.get_by_label("Counter name")
    save = dialog.locator("#save-counter")
    desk.locator("#add-counter").click()
    expect(name).to_be_focused()
    expect(name).to_have_attribute("placeholder", "Counter 3")
    name.press("Enter")
    third = desk.locator("article").last
    expect(third).to_have_accessible_name("Counter 3")
    expect(third.get_by_role("button", name="Edit counter")).to_be_focused()
    third.get_by_role("button", name="Edit counter").click()
    name.fill("Pharmacy")
    save.click()
    expect(third).to_have_accessible_name("Pharmacy Counter 3")
    expect(other.locator("article").last).to_have_accessible_name("Pharmacy Counter 3", timeout=8000)
    desk.locator("#add-counter").click()
    name.fill("pharmacy")
    # Keep the queue refresh pending after the rejection. Dismissal must
    # work immediately, but the next write must wait for reconciliation.
    pending = []
    desk.route("**/api/staff/queue", pending.append)
    save.click()
    expect(dialog.get_by_role("alert")).to_contain_text("already in use")
    expect(dialog.locator("#cancel-counter")).to_be_enabled()
    expect(save).to_be_disabled()
    desk.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(desk.locator("#issue")).to_be_disabled()
    pending[-1].continue_()
    desk.unroute("**/api/staff/queue")
    expect(desk.locator("#add-counter")).to_be_focused()
    desk.locator("#issue").click()
    expect(desk.locator("#receipt")).to_be_visible()
    expect(desk.locator("#number")).to_have_text("1")
    assert not errors, errors
    link = desk.locator("#link").input_value()
    desk.keyboard.press("Escape")
    visitor = browser.new_page(viewport={"width": 360, "height": 740})
    visitor.goto(link)
    expect(visitor.locator("#status")).to_have_text("Waiting")
    third.locator(".call").click()
    expect(third.locator(".busy")).to_be_visible()
    expect(third.get_by_label("Delete counter")).to_be_disabled()
    expect(board.locator(".calls")).to_contain_text("Pharmacy", timeout=8000)
    expect(board.locator(".calls")).to_contain_text("काउंटर 3")
    expect(visitor.locator("#status")).to_have_text("Go to Pharmacy (Counter 3)")
    visitor.locator("#language").select_option("hi")
    expect(visitor.locator("#status")).to_have_text("Pharmacy (काउंटर 3) पर जाएँ")
    verify_call(board, "hi", [0, 2, 13, 4, 14])
    third.locator(".finish").click()
    expect(third.locator(".free")).to_be_visible()
    desk.set_viewport_size({"width": 360, "height": 740})
    third.get_by_label("Edit counter").click()
    name.fill("")
    save.click()
    expect(third).to_have_accessible_name("Counter 3")
    assert desk.evaluate("document.documentElement.scrollWidth <= innerWidth")
    third.get_by_label("Delete counter").click()
    expect(dialog.get_by_text("Cancel")).to_be_focused()
    dialog.get_by_text("Cancel").click()
    expect(desk.locator("article")).to_have_count(3)
    third.get_by_label("Delete counter").click()
    save.click()
    expect(other.locator("article")).to_have_count(2, timeout=8000)
    desk.reload()
    expect(desk.locator("article")).to_have_count(2)
    desk.locator("#language").select_option("hi")
    desk.get_by_role("button", name="काउंटर जोड़ें").click()
    expect(dialog.locator("#counter-name")).to_have_attribute("placeholder", "काउंटर 3")
    save.click()
    expect(third).to_have_accessible_name("काउंटर 3")
    assert desk.evaluate("document.documentElement.scrollWidth <= innerWidth")


if __name__ == "__main__":
    run_browser_check(check_counters, https=True)
