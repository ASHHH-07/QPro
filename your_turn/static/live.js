import { t } from "./language.js";

const interval = 3000;
const interrupted = "Updates interrupted. Information may be out of date. Retrying automatically.";

// A single in-flight GET per page. Superseded responses must never overwrite a
// newer snapshot, including the read immediately after a staff action.
export function watch(url, { render, options = {}, unauthorized, connectionChanged }) {
  const banner = document.querySelector("#connection");
  const badge = document.querySelector("#live");
  let state = "Connecting…";
  let current, timer, restoredTimer;
  let stopped = false;

  function display() {
    badge.hidden = !state || state === interrupted;
    badge.lang = document.documentElement.lang;
    badge.textContent = t(state);
    badge.classList.toggle("free", state === "Live");
    banner.textContent = state === interrupted ? t(interrupted) : "";
  }

  function setState(next) {
    if (state === next) return;
    const restored = state === interrupted && next === "Live";
    state = next;
    clearTimeout(restoredTimer);
    display();
    if (restored) {
      banner.textContent = t("Updates restored.");
      restoredTimer = setTimeout(display, 3500);
    }
    connectionChanged?.(next === "Live");
  }

  function pause() {
    clearTimeout(timer);
    current?.abort();
    current = null;
  }

  async function refresh() {
    pause();
    if (stopped) return;
    if (!navigator.onLine) setState(interrupted);
    if (document.hidden || !navigator.onLine) return;
    const request = new AbortController();
    current = request;
    const timeout = setTimeout(() => request.abort(), 8000);
    try {
      const response = await fetch(url, {
        ...options, signal: request.signal, cache: "no-store", redirect: "error",
      });
      if (current !== request) return;
      if (response.status === 401 || response.status === 403) {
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
    } catch {
      if (current === request) setState(interrupted);
    } finally {
      clearTimeout(timeout);
      if (current === request && !stopped) {
        current = null;
        timer = setTimeout(refresh, interval);
      }
    }
  }

  document.addEventListener("languagechange", display);
  document.addEventListener("visibilitychange", refresh);
  window.addEventListener("online", refresh);
  window.addEventListener("offline", refresh);
  window.addEventListener("pagehide", pause);
  window.addEventListener("pageshow", event => { if (event.persisted) refresh(); });
  document.querySelector("[data-refresh]").addEventListener("click", refresh);
  display();
  refresh();
  return refresh;
}
