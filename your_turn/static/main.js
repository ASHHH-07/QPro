import { categoryLabel, setupLanguage, t } from "./language.js";
import { watch } from "./live.js";
import { setupPreview } from "./sound.js";
import { setupBoard } from "./board.js";
import { setupDesk } from "./desk.js";
import { setupAlerts } from "./alerts.js";
import { setupScanner } from "./scanner.js";

function showCall(page, id) {
  // Install the listener before requesting the single-use handoff.
  const label = page.querySelector("#ticket-number");
  const status = page.querySelector("#status");
  const message = page.querySelector("#message");
  page.querySelector("[data-refresh]").hidden = true;
  const fallback = () => {
    navigator.serviceWorker?.removeEventListener("message", receive);
    history.replaceState(null, "", "/ticket");
    setupTicket(page);
  };
  const timer = setTimeout(fallback, 5000);
  function receive(event) {
    const data = event.data;
    if (data?.id !== id || event.origin !== location.origin) return;
    clearTimeout(timer);
    navigator.serviceWorker.removeEventListener("message", receive);
    history.replaceState(null, "", "/ticket");
    page.dataset.state = "called";
    for (const node of [label, status]) {
      node.lang = data.lang;
      node.dir = data.dir;
    }
    label.textContent = data.title;
    status.textContent = data.body;
    // This is a timestamped receipt, never a claim that the call is still live.
    message.textContent = t("Called") + " · " + new Date(data.timestamp || Date.now()).toLocaleString();
    setupScanner(page);
  }
  navigator.serviceWorker?.addEventListener("message", receive);
  navigator.serviceWorker?.getRegistration().then(reg => reg?.active?.postMessage({ call: id })).catch(() => {});
}

function setupTicket(page) {
  const fragment = location.hash.slice(1);
  if (/^call-[0-9a-f-]{36}$/.test(fragment)) return showCall(page, fragment.slice(5));
  const token = page.dataset.legacyOrg && fragment ? page.dataset.legacyOrg + "." + fragment : fragment;
  const ticketKey = /^(?:[0-9a-f]{32}\.)?[\w-]{43}$/;
  const alerts = setupAlerts(token);
  let ticket;
  const heading = page.querySelector("#ticket-number");
  const region = page.querySelector("#ticket-update");

  function display() {
    // Compose off-screen so assistive technology receives one mutation for
    // the entire announcement, including the ticket number and destination.
    const update = region.firstElementChild.cloneNode(true);
    const status = update.querySelector("#status");
    const message = update.querySelector("#message");
    heading.textContent = ticket ? t("Ticket") + " " + (ticket.prefix || "") + ticket.number : t("Your ticket");
    const org = page.querySelector("#ticket-organization");
    org.hidden = !ticket?.organization;
    org.textContent = ticket?.organization || "";
    page.querySelector("#ticket-category").textContent = ticket ? categoryLabel(ticket.category) : "";
    update.querySelector("#spoken-number").textContent = ticket ? heading.textContent + ". " : "";
    page.dataset.state = ticket?.status ?? "";
    const estimate = page.querySelector("#estimate");
    estimate.hidden = ticket?.status !== "waiting";
    estimate.textContent = estimate.hidden ? "" : t("Ahead in your category") + " · " + ticket.ahead +
      (ticket.minutes == null ? "" : " · " + t("Estimated wait") + " " + ticket.minutes + " min");
    page.querySelector(".cancel-visit").hidden = estimate.hidden;
    page.querySelector("#rating").hidden = ticket?.status !== "closed" || !ticket.can_rate;
    const logo = page.querySelector(".org-logo");
    logo.hidden = !ticket?.logo;
    if (ticket?.logo) logo.src = ticket.logo;
    if (!token) {
      status.textContent = "";
      message.textContent = "";
    } else if (ticket === null) {
      status.textContent = t("Ticket unavailable");
      message.textContent = t("This link is invalid or expired. Please ask reception for help.");
    } else if (!ticket) {
      status.textContent = t("Checking ticket…");
    } else if (ticket.status === "called") {
      const numbered = t("Counter") + " " + ticket.counter;
      const destination = ticket.counter_name ? ticket.counter_name + " (" + numbered + ")" : numbered;
      status.textContent = t("Go to {destination}", { destination });
      message.textContent = t("You’ve been called. Please have your ticket ready.");
    } else if (ticket.status === "cancelled" || ticket.status === "missed") {
      status.textContent = t(ticket.status === "missed" ? "Missed call" : "Cancelled");
      message.textContent = ticket.status === "missed" ? t("Please contact reception.") : "";
    } else if (ticket.status === "closed") {
      status.textContent = t("Closed");
      message.textContent = t("Your visit at the counter is complete.");
    } else {
      status.textContent = t("Waiting");
      message.textContent = t("Please take a seat. This page updates automatically.");
    }
    region.replaceChildren(update);
  }

  function invalid() {
    ticket = null;
    alerts(false);
    page.querySelector("[data-refresh]").hidden = true;
    display();
  }

  document.addEventListener("languagechange", display);
  if (!token) {
    setupScanner(page);
    page.querySelector("[data-refresh]").hidden = true;
    display();
    return;
  }
  if (!ticketKey.test(token)) return invalid();
  display();
  const refresh = watch(page.dataset.ticket, {
    options: { headers: { "X-Ticket-Details": "1", Authorization: `Bearer ${token}` }, credentials: "omit" },
    unauthorized: invalid,
    render(data) {
      // Leave the live region alone on unchanged polls.
      if (JSON.stringify(ticket) === JSON.stringify(data)) return;
      const called = ticket?.status === "waiting" && data.status === "called";
      ticket = data;
      display();
      alerts(ticket.status === "waiting", called);
      const banner = page.querySelector("#call-banner");
      if (called) {
        banner.textContent = heading.textContent + " · " + region.querySelector("#status").textContent;
        banner.hidden = false;
        setTimeout(() => { banner.hidden = true; }, 8000);
      } else if (ticket.status !== "called") {
        banner.hidden = true;
      }
    },
  });
  navigator.serviceWorker?.addEventListener("message", event => {
    if (event.data?.refreshTicket) refresh();
  });
  async function change(data) {
    const result = page.querySelector("#visitor-result");
    try {
      const response = await fetch("/api/ticket/action", { method: "PUT", credentials: "omit", redirect: "error",
        headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
        body: JSON.stringify(data), signal: AbortSignal.timeout(10000) });
      result.textContent = response.ok ? (data.rating ? t("Thank you for your feedback.") : "") : "The ticket changed. Check its status.";
    } catch {
      result.textContent = "Could not confirm the change. Refresh to check.";
    }
    refresh();
  }
  page.querySelector(".cancel-visit").addEventListener("click", () => {
    if (window.confirm(t("Cancel this ticket and leave the queue?"))) change({ action: "cancel" });
  });
  page.querySelector("#rating").addEventListener("submit", event => {
    event.preventDefault();
    change({rating: Number(page.querySelector("#score").value)});
  });
}

await setupLanguage();
const page = document.querySelector("main");
if (page.hasAttribute("data-ticket")) {
  window.addEventListener("hashchange", () => location.reload());
  setupTicket(page);
}
if (page.hasAttribute("data-board")) setupBoard(page);
const preview = page.querySelector("#announcement-preview");
if (preview) setupPreview(preview);
if (page.hasAttribute("data-queue")) setupDesk(page);

const copyInvite = document.querySelector("#copy-invite");
copyInvite?.addEventListener("click", async () => {
  const input = document.querySelector("#invite");
  const result = document.querySelector("#copied");
  try {
    await navigator.clipboard.writeText(input.value);
    result.textContent = t("Setup code copied.");
  } catch {
    input.focus();
    input.select();
    result.textContent = t("Copy the selected code.");
  }
});
