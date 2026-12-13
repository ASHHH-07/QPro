import { t } from "./language.js";

const unavailable = "Alerts are unavailable here. Follow this page or the room display.";
const blocked = "Notifications are blocked. You can still follow this page or the room display.";
const iphone = "On iPhone or iPad, copy the ticket link. In Safari, tap Share, then Add to Home Screen. Open Your Turn, paste the link and enable alerts.";
const failed = "Couldn’t confirm your alert settings. Try again or follow this page.";
const info = "One alert for this ticket. Your number and counter may appear on your lock screen.";
const enabled = "Alerts are on for this ticket on this device.";
const off = "Alerts are off for this ticket on this device.";

async function deviceId(endpoint) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(endpoint));
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
}

export function setupAlerts(token) {
  const panel = document.querySelector("#alerts");
  const button = panel.querySelector("button");
  const message = panel.querySelector("p");
  let registration, publicKey, subscription, note;
  let busy = false;
  let on = false;

  async function request(method, data, extra = {}) {
    const response = await fetch("/api/ticket/push", {
      method, credentials: "omit", redirect: "error", cache: "no-store",
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json", ...extra },
      body: JSON.stringify(data), signal: AbortSignal.timeout(10000),
    });
    if (!response.ok) throw new Error("Alert settings unavailable");
    if (method === "GET") return response.json();
  }

  function render() {
    button.hidden = !publicKey && note !== failed;
    button.disabled = busy;
    button.classList.toggle("primary", !on);
    const label = note === failed ? "Check alert settings" :
      on ? "Turn off alerts" : "Notify me when it's my turn";
    button.querySelector("span").textContent = t(label);
    message.textContent = t(note);
  }

  async function check() {
    const ios = /iPad|iPhone|iPod/.test(navigator.userAgent) ||
      (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
    if (ios && !navigator.standalone && !matchMedia("(display-mode: standalone)").matches) {
      note = iphone;
      return;
    }
    if (!isSecureContext || !navigator.serviceWorker || !window.PushManager ||
        !window.Notification || !window.crypto?.subtle) {
      note = unavailable;
      return;
    }
    if (Notification.permission === "denied") {
      note = blocked;
      publicKey = null;
      return;
    }
    await navigator.serviceWorker.register("/ticket-worker.js", { scope: "/ticket" });
    registration = await navigator.serviceWorker.ready;
    subscription = await registration.pushManager.getSubscription();
    const headers = subscription ? { "X-Subscription-ID": await deviceId(subscription.endpoint) } : {};
    const settings = await request("GET", undefined, headers);
    publicKey = settings.publicKey;
    on = Boolean(settings.language);
    note = on ? enabled : info;
    if (on && settings.language !== document.documentElement.lang) await save();
  }

  async function save() {
    // An old tab changing language must never undo an opt-out in another tab.
    let language;
    do {
      language = document.documentElement.lang;
      const headers = on ? { "If-Match": "*" } : {};
      await request("PUT", { ...subscription.toJSON(), language }, headers);
      on = true;
    } while (language !== document.documentElement.lang && !panel.hidden);
    note = enabled;
  }

  async function toggle() {
    if (note === failed) return check();
    if (on) {
      // A browser subscription can also serve another ticket on this device.
      await request("DELETE", { endpoint: subscription.endpoint });
      on = false;
      note = off;
      return;
    }
    // Keep the permission prompt in the direct tap handler, including on iOS.
    const permission = await Notification.requestPermission();
    if (permission !== "granted") {
      note = permission === "denied" ? blocked : info;
      if (permission === "denied") publicKey = null;
      return;
    }
    subscription = await registration.pushManager.subscribe({
      userVisibleOnly: true, applicationServerKey: publicKey,
    });
    await save();
  }

  async function run(action) {
    busy = true;
    button.disabled = true;
    try {
      await action();
    } catch {
      note = failed;
    } finally {
      busy = false;
      render();
    }
  }

  button.addEventListener("click", () => run(toggle));
  document.addEventListener("languagechange", () => {
    if (panel.hidden || !note) return;
    render();
    if (on && !busy && note !== failed) run(save);
  });
  return waiting => {
    panel.hidden = !waiting;
    if (waiting && !note && !busy) run(check);
  };
}
