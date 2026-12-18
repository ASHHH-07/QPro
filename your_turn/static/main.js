import { categoryLabel, setupLanguage, t } from "./language.js";
import { watch } from "./live.js";
import { setupBoard } from "./board.js";
import { setupDesk } from "./desk.js";
import { setupAlerts } from "./alerts.js";

function setupTicket(page) {
  const token = location.hash.slice(1);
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
    heading.textContent = ticket ? t("Ticket") + " " + ticket.number : t("Your ticket");
    page.querySelector("#ticket-category").textContent = ticket ? categoryLabel(ticket.category) : "";
    update.querySelector("#spoken-number").textContent = ticket ? heading.textContent + ". " : "";
    page.dataset.state = ticket?.status ?? "";
    if (!token) {
      status.textContent = t("Open ticket");
      message.textContent = t("Copy the link from your browser to open this ticket here.");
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
  window.addEventListener("hashchange", () => location.reload());
  if (!token) {
    // The installed app starts at /ticket, without any visitor credential.
    const form = page.querySelector("#open-ticket");
    const input = form.querySelector("input");
    form.hidden = false;
    input.addEventListener("input", () => input.setCustomValidity(""));
    form.addEventListener("submit", event => {
      event.preventDefault();
      const link = input.value.trim();
      if (link.startsWith(location.origin + "/") &&
          /^\/ticket(?:\/[0-9a-f]{16})?#[\w-]{43}$/.test(link.slice(location.origin.length))) {
        input.value = "";
        location.replace(link);
      } else {
        input.setCustomValidity(t("Paste a ticket link from this site."));
        input.reportValidity();
      }
    });
  }
  if (!/^[\w-]{43}$/.test(token)) return invalid();
  display();
  watch(page.dataset.ticket, {
    options: { headers: { Authorization: `Bearer ${token}` }, credentials: "omit" },
    unauthorized: invalid,
    render(data) {
      // Leave the live region alone on unchanged polls.
      if (ticket?.status === data.status && ticket.counter === data.counter) return;
      ticket = data;
      display();
      alerts(ticket.status === "waiting");
    },
  });
}

await setupLanguage();
const page = document.querySelector("main");
if (page.hasAttribute("data-ticket")) setupTicket(page);
if (page.hasAttribute("data-board")) setupBoard(page);
if (page.hasAttribute("data-queue")) setupDesk(page);
