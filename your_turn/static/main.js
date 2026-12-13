import { setupLanguage, t } from "./language.js";
import { watch } from "./live.js";
import { setupBoard } from "./board.js";
import { setupDesk } from "./desk.js";

function setupTicket(page) {
  const token = location.hash.slice(1);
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
    update.querySelector("#spoken-number").textContent = ticket ? heading.textContent + ". " : "";
    page.dataset.state = ticket?.status ?? "";
    if (ticket === null) {
      status.textContent = t("Ticket unavailable");
      message.textContent = t("This link is invalid or expired. Please ask reception for help.");
    } else if (!ticket) {
      status.textContent = t("Checking ticket…");
    } else if (ticket.status === "called") {
      status.textContent = t("Go to Counter {counter}", ticket);
      message.textContent = t("It’s your turn. Please have your ticket ready.");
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
    page.querySelector("[data-refresh]").hidden = true;
    display();
  }

  document.addEventListener("languagechange", display);
  window.addEventListener("hashchange", () => location.reload());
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
    },
  });
}

setupLanguage();
const page = document.querySelector("main");
if (page.hasAttribute("data-ticket")) setupTicket(page);
if (page.hasAttribute("data-board")) setupBoard(page);
if (page.hasAttribute("data-queue")) setupDesk(page);
