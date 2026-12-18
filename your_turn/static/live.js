import { t } from "./language.js";

const interval = 3000;
const interrupted = "Updates interrupted. Information may be out of date. Retrying automatically.";

// A single in-flight GET per page. Superseded responses must never overwrite a
// newer snapshot, including the read immediately after a staff action.
export function watch(url, { render, options = {}, unauthorized, connectionChanged }) {
  const banner = document.querySelector("#connection");
  const button = document.querySelector("[data-refresh]");
  const badge = document.querySelector("#live");
  let state = "Connecting…";
  let current, timer, messageTimer;
  let message = "";
  let stopped = false;

  function display() {
    badge.hidden = !state || state === interrupted;
    badge.lang = document.documentElement.lang;
    badge.textContent = t(state);
    badge.classList.toggle("free", state === "Live");
    banner.textContent = state === interrupted ? t(interrupted) : t(message);
  }

  function showMessage(text, temporary = false) {
    clearTimeout(messageTimer);
    message = text;
    display();
    if (temporary) messageTimer = setTimeout(() => showMessage(""), 3500);
  }

  function setState(next) {
    if (state === next) return;
    const restored = state === interrupted && next === "Live";
    state = next;
    showMessage(restored ? "Updates restored." : "", restored);
    connectionChanged?.(next === "Live");
  }

  function pause() {
    clearTimeout(timer);
    current?.abort();
    current = null;
    if (button?.hasAttribute("aria-busy")) button.removeAttribute("aria-busy");
    if (message === "Refreshing…") showMessage("");
  }

  async function refresh({ success } = {}) {
    pause();
    if (stopped) return;
    if (!navigator.onLine) setState(interrupted);
    if (document.hidden || !navigator.onLine) return;
    const request = new AbortController();
    current = request;
    if (success) {
      button?.setAttribute("aria-busy", "true");
      showMessage("Refreshing…");
    }
    const timeout = setTimeout(() => request.abort(), 8000);
    try {
      const response = await fetch(url, {
        ...options, signal: request.signal, cache: "no-store", redirect: "error",
      });
      if (current !== request) return;
      if (response.status === 401) {
        stopped = true;
        setState("");
        unauthorized();
        return;
      }
      if (!response.ok) throw new Error("Update failed");
      const data = await response.json();
      if (current !== request) return;
      render(data, response.headers);
      setState("Live");
      if (success) showMessage(success, true);
    } catch {
      if (current === request) setState(interrupted);
    } finally {
      clearTimeout(timeout);
      if (current === request) {
        current = null;
        button?.removeAttribute("aria-busy");
        if (!stopped) timer = setTimeout(refresh, interval);
      }
    }
  }

  document.addEventListener("languagechange", display);
  document.addEventListener("visibilitychange", refresh);
  window.addEventListener("online", refresh);
  window.addEventListener("offline", refresh);
  window.addEventListener("pagehide", pause);
  window.addEventListener("pageshow", event => { if (event.persisted) refresh(); });
  button?.addEventListener("click", () => {
    if (!button.hasAttribute("aria-busy")) refresh({ success: "Refreshed." });
  });
  display();
  refresh();
  return refresh;
}
