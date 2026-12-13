import { t, translate } from "./language.js";
import { watch } from "./live.js";

function setupReceipt() {
  const receipt = document.querySelector("#receipt");
  const link = receipt.querySelector("#link");
  const qr = receipt.querySelector("#qr");
  const status = receipt.querySelector("#copy-status");
  receipt.querySelector("#print").addEventListener("click", () => window.print());
  receipt.querySelector("#copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(link.value);
      status.textContent = t("Link copied. Share only with this visitor.");
    } catch {
      link.focus();
      link.select();
      status.textContent = t("Link selected. Use your device’s Copy command.");
    }
  });
  for (const button of receipt.querySelectorAll(".dismiss")) {
    button.addEventListener("click", () => receipt.close());
  }
  receipt.addEventListener("close", () => {
    link.value = "";
    qr.removeAttribute("src");
    document.querySelector("#issue").focus();
  });
  return ticket => {
    receipt.querySelector("#number").textContent = ticket.number;
    link.value = ticket.link;
    qr.src = ticket.qr;
    status.textContent = t("Share only with this visitor. Valid for 24 hours.");
    receipt.showModal();
  };
}

function showTime(element, seconds) {
  if (!seconds) return;
  const date = new Date(seconds * 1000);
  element.dataset.time = seconds;
  element.dateTime = date.toISOString();
  element.textContent = date.toLocaleTimeString(document.documentElement.lang, {
    hour: "numeric", minute: "2-digit",
  });
  element.title = date.toLocaleString(document.documentElement.lang);
}

function updateCounter(card, counter) {
  const busy = Boolean(counter.ticket_id);
  const close = card.querySelector(".finish");
  const call = card.querySelector(".call");
  const wasFocused = card.contains(document.activeElement);
  card.querySelector(".busy").hidden = !busy;
  card.querySelector(".free").hidden = busy;
  card.querySelector(".active").hidden = !busy;
  card.querySelector("p").hidden = busy;
  close.hidden = !busy;
  call.hidden = busy;
  if (busy) {
    card.querySelector("b").textContent = counter.number;
    showTime(card.querySelector("time"), counter.called_at);
    close.dataset.post = close.dataset.url.replace("/0/close", "/" + counter.ticket_id + "/close");
  }
  if (wasFocused) (busy ? close : call).focus({ preventScroll: true });
}

function updateWaiting(page, waiting) {
  const list = page.querySelector("ol");
  page.querySelector(".count").textContent = waiting.length;
  page.querySelector(".empty").hidden = waiting.length > 0;
  list.hidden = !waiting.length;
  list.replaceChildren(...waiting.map((ticket, index) => {
    const row = page.querySelector("template").content.firstElementChild.cloneNode(true);
    row.querySelector("b").textContent = ticket.number;
    row.querySelector(".badge").hidden = index !== 0;
    showTime(row.querySelector("time"), ticket.issued_at);
    translate(row);
    return row;
  }));
}

export function setupDesk(page) {
  const showReceipt = setupReceipt();
  const notice = page.querySelector("#notice");
  const actions = page.querySelectorAll("[data-post]");
  let previous;
  let writing = false;
  let connected = false;
  let error, errorCounter;

  function displayError() {
    notice.hidden = !error;
    notice.textContent = error ? t(error, { counter: errorCounter }) : "";
  }

  function enableActions() {
    for (const action of actions) {
      const empty = action.matches(".call") && !previous?.waiting.length;
      action.setAttribute("aria-disabled", String(writing || !connected || empty));
    }
  }

  function render(queue) {
    if (JSON.stringify(queue.waiting) !== JSON.stringify(previous?.waiting)) {
      updateWaiting(page, queue.waiting);
    }
    for (const counter of queue.counters) {
      const old = previous?.counters.find(c => c.counter === counter.counter);
      if (old?.ticket_id !== counter.ticket_id) {
        updateCounter(page.querySelector(`[data-counter="${counter.counter}"]`), counter);
      }
    }
    previous = queue;
    enableActions();
  }

  const refresh = watch(page.dataset.queue, {
    render,
    unauthorized: () => location.reload(),
    connectionChanged(live) {
      connected = live;
      enableActions();
    },
  });

  // A lost response may follow a successful commit. Reconcile with a GET,
  // never by automatically retrying a POST.
  async function submit(button) {
    if (button.getAttribute("aria-disabled") === "true") return;
    writing = true;
    enableActions();
    error = null;
    displayError();
    const url = button.dataset.post;
    try {
      const response = await fetch(url, {
        method: "POST",
        headers: { "X-CSRF-Token": document.querySelector("input[name=csrf]").value },
        signal: AbortSignal.timeout(15000),
      });
      if (response.status === 401) return location.reload();
      if (response.status === 403) {
        error = "Session changed. Reload this page to continue.";
      } else if (response.status === 409) {
        const conflict = (await response.json()).error;
        errorCounter = button.closest("[data-counter]")?.dataset.counter;
        error = conflict.replace(/^Counter \d+ /, "Counter {counter} ");
      } else if (!response.ok) {
        throw new Error("Action failed");
      } else if (button.id === "issue") {
        showReceipt(await response.json());
      }
    } catch {
      error = "Could not confirm the action. Check the queue before trying again.";
    } finally {
      displayError();
      await refresh();
      writing = false;
      enableActions();
    }
  }

  enableActions();
  for (const action of actions) action.addEventListener("click", () => submit(action));
  document.addEventListener("languagechange", () => {
    displayError();
    for (const time of page.querySelectorAll("[data-time]")) showTime(time, time.dataset.time);
  });
}
