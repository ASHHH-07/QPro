"""HTTPS integration check with a simulated push service, no external delivery."""

from playwright.sync_api import expect

from .browser_smoke import run_browser_check


def check_push(browser, origin, password):
    context = browser.new_context()
    desk = context.new_page()
    desk.goto(origin + "/staff")
    desk.get_by_label("Username").fill("staff")
    desk.get_by_label("Password").fill(password)
    desk.get_by_role("button", name="Sign in").click()
    links = []
    for _ in range(2):
        desk.locator("#issue").click()
        expect(desk.locator("#receipt")).to_be_visible()
        links.append(desk.locator("#link").input_value())
        desk.keyboard.press("Escape")
    assert all(link.startswith(origin + "/ticket#") for link in links)
    board = context.new_page()
    board.goto(origin + "/board")

    visitor = browser.new_context(viewport={"width": 360, "height": 740})
    visitor.add_init_script("""
      window.prompts = 0;
      Notification.requestPermission = async () => {
        window.prompts++;
        return window.deny ? "denied" : "granted";
      };
      const saved = () => {
        const data = JSON.parse(localStorage.mock || "null");
        return data && {...data, toJSON: () => data};
      };
      PushManager.prototype.getSubscription = async () => saved();
      PushManager.prototype.subscribe = async function(options) {
        if (!options.userVisibleOnly) throw new Error("Missing visibility option");
        localStorage.mock = JSON.stringify({
          endpoint: "https://fcm.googleapis.com/fcm/send/test",
          keys: {p256dh: options.applicationServerKey, auth: "AAAAAAAAAAAAAAAAAAAAAA"}
        });
        return saved();
      };
    """)
    page = visitor.new_page()
    page.goto(origin + "/ticket")
    page.locator("#private-link").fill("https://example.org/ticket#" + "a" * 43)
    page.locator("#open-ticket button").click()
    assert page.url == origin + "/ticket"
    page.locator("#private-link").fill(links[0])
    page.locator("#open-ticket button").click()
    expect(page.locator("#status")).to_have_text("Waiting")
    notify = page.locator("#notify")
    expect(notify).to_have_text("Notify me when it's my turn", timeout=10000)
    assert page.evaluate("prompts") == 0
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    notify.press("Enter")
    expect(notify).to_have_text("Turn off alerts")
    assert page.evaluate("prompts") == 1
    page.reload()
    expect(notify).to_have_text("Turn off alerts")
    notify.click()
    expect(page.locator("#alert-message")).to_contain_text("Alerts are off")
    page.reload()
    expect(notify).to_have_text("Notify me when it's my turn")
    notify.click()
    expect(notify).to_have_text("Turn off alerts")
    with page.expect_response(lambda r: r.request.method == "PUT") as result:
        page.locator("#language").select_option("hi")
    assert result.value.ok and result.value.request.post_data_json["language"] == "hi"
    expect(notify).to_have_text("सूचनाएँ बंद करें")

    other = visitor.new_page()
    other.goto(links[1])
    other.locator("#language").select_option("en")
    expect(other.locator("#notify")).to_have_text("Notify me when it's my turn")
    other.evaluate("window.deny = true")
    other.locator("#notify").click()
    expect(other.locator("#alert-message")).to_contain_text("blocked")
    desk.locator(".call").last.click()
    expect(page.locator("#status")).to_have_text("काउंटर 2 पर जाएँ", timeout=10000)
    expect(notify).to_be_hidden()
    expect(other.locator("#status")).to_have_text("Waiting")
    desk.locator(".call").first.click()
    expect(other.locator("#status")).to_have_text("Go to Counter 1", timeout=10000)
    expect(board.locator(".calls")).to_contain_text("Ticket 2", timeout=10000)

    # Dispatch a push in the registered worker and capture its notification.
    worker = visitor.service_workers[0]
    result = worker.evaluate("""async () => {
      let shown;
      self.registration.showNotification = async (title, options) => {shown = {title, ...options}};
      const event = new PushEvent("push", {
        data: JSON.stringify({title: "Ticket 1", body: "Go to Counter 2", lang: "en"})
      });
      self.dispatchEvent(event);
      return shown;
    }""")
    assert result["title"] == "Ticket 1" and result["body"] == "Go to Counter 2"


if __name__ == "__main__":
    run_browser_check(check_push, https=True)
