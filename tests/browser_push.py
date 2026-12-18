"""HTTPS integration check with a simulated push service, no external delivery."""

import hashlib
import io

import segno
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
      window.tones = 0;
      const start = OscillatorNode.prototype.start;
      OscillatorNode.prototype.start = function(...args) {
        window.tones++;
        return start.apply(this, args);
      };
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
    expect(page.locator("#private-link, #open-ticket")).to_have_count(0)
    expect(page.locator("#scan-ticket")).to_be_visible()

    def scan(link):
        image = io.BytesIO()
        segno.make(link, micro=False).save(image, kind="png", scale=7)
        page.locator("#ticket-image").set_input_files(
            {"name": "ticket.png", "mimeType": "image/png", "buffer": image.getvalue()}
        )

    scan("https://example.org/ticket#" + "a" * 43)
    expect(page.locator("#visitor-result")).to_contain_text("Ticket unavailable")
    assert page.url == origin + "/ticket"
    scan(links[0])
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
    page.locator("#test-chime").click()
    page.wait_for_function("tones === 3")
    notify.click()
    expect(page.locator("#test-chime")).to_be_hidden()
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

    expect(page.locator("#call-banner")).to_contain_text("काउंटर 2")
    assert page.evaluate("tones") == 3
    assert other.evaluate("tones") == 0
    # Simulate the OS boundary but use the real worker, clients and QR page.
    secret = links[0].split("#")[1]
    ref = hashlib.sha256(hashlib.sha256(secret.encode()).digest()).hexdigest()[:32]
    worker = visitor.service_workers[0]
    result = worker.evaluate("""async ref => {
      self.registration.showNotification = async (title, options) => {
        self.shown = {title, ...options};
      };
      self.dispatchEvent(new PushEvent("push", {
        data: JSON.stringify({title: "Ticket 1", body: "Go to Counter 2", lang: "en", ref})
      }));
      WindowClient.prototype.focus = async function() { self.focused = this.id; return this; };
      self.clients.openWindow = async url => { self.opened = url; };
      self.clickAlert = () => {
        const event = new Event("notificationclick");
        event.notification = {...self.shown, close() {}, timestamp: Date.now()};
        event.waitUntil = promise => { self.done = promise; };
        self.dispatchEvent(event);
      };
      return self.shown;
    }""", ref)
    assert result["title"] == "Ticket 1" and result["body"] == "Go to Counter 2"
    assert result["silent"] is False and result["vibrate"] and result["requireInteraction"]
    assert result["tag"] == "qpro-" + ref and result["renotify"]
    assert secret not in str(result)
    assert worker.evaluate("""async expected => {
      self.clickAlert();
      await self.done;
      const tab = self.focused && await self.clients.get(self.focused);
      return Boolean(tab && tab.url === expected);
    }""", links[0])
    page.close()
    worker.evaluate("self.opened = null; self.clickAlert()")
    for _ in range(40):
        path = worker.evaluate("self.opened")
        if path:
            break
        other.wait_for_timeout(100)
    assert path and path.startswith("/ticket#call-") and secret not in path
    receipt = visitor.new_page()
    receipt.goto(origin + path)
    expect(receipt.locator("#status")).to_have_text("Go to Counter 2")
    expect(receipt.locator("#ticket-number")).to_have_text("Ticket 1")
    expect(receipt.locator("#private-link, #open-ticket")).to_have_count(0)
    expect(receipt.locator(".cancel-visit")).to_be_hidden()
    assert receipt.url == origin + "/ticket"
    assert other.evaluate("tones") == 0


if __name__ == "__main__":
    run_browser_check(check_push, https=True)
