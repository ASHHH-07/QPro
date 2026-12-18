import { categoryLabel, t, translate } from "./language.js";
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
    const category = document.querySelector("#issue-category");
    (category.value ? document.querySelector("#issue") : category).focus();
  });
  return ticket => {
    receipt.querySelector("#number").textContent = (ticket.prefix || "") + ticket.number;
    receipt.querySelector("#receipt-category").textContent = categoryLabel(ticket.category);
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

function makeCounter(section, counter) {
  const card = section.querySelector("template").content.firstElementChild.cloneNode(true);
  card.dataset.counter = counter.id;
  const heading = card.querySelector("h3");
  heading.id = "counter-" + counter.id;
  card.setAttribute("aria-labelledby", heading.id);
  for (const button of card.querySelectorAll("[aria-describedby]")) {
    button.setAttribute("aria-describedby", heading.id);
  }
  card.querySelector(".slot").textContent = counter.counter;
  card.querySelector(".call").dataset.post = section.dataset.url + "/" + counter.id + "/call-next";
  translate(card);
  return card;
}

function updateCounter(card, counter) {
  card.dataset.category = counter.category;
  const name = card.querySelector(".custom-name");
  name.hidden = !counter.name;
  name.textContent = counter.name || "";
  const busy = Boolean(counter.ticket_id);
  const close = card.querySelector(".finish");
  const call = card.querySelector(".call");
  const wasFocused = [close, call].includes(document.activeElement);
  card.querySelector(".busy").hidden = !busy;
  card.querySelector(".free").hidden = busy;
  card.querySelector(".active").hidden = !busy;
  card.querySelector("p").hidden = busy;
  close.hidden = !busy;
  card.querySelector(".service-tools").hidden = !busy;
  for (const button of card.querySelectorAll("[data-service]")) {
    button.dataset.post = "/api/staff/tickets/" + counter.ticket_id + "/" + button.dataset.service;
  }
  call.hidden = busy;
  if (busy) {
    card.querySelector("b").textContent = document.querySelector(".desk").dataset.prefix + counter.number;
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
  const seen = new Set();
  list.replaceChildren(...waiting.map(ticket => {
    const row = page.querySelector("#waiting-row").content.firstElementChild.cloneNode(true);
    row.querySelector("b").textContent = page.dataset.prefix + ticket.number + (ticket.priority ? " · Priority" : "");
    row.querySelector(".badge").hidden = seen.has(ticket.category);
    seen.add(ticket.category);
    row.querySelector(".category-tag").textContent = categoryLabel(ticket.category);
    showTime(row.querySelector("time"), ticket.issued_at);
    translate(row);
    return row;
  }));
}

export function setupDesk(page) {
  const showReceipt = setupReceipt();
  const notice = page.querySelector("#notice");
  const section = page.querySelector(".counters");
  const rights = new Set(page.dataset.rights.split(","));
  if (!rights.has("issue")) {
    page.querySelector("#issue").hidden = true;
    page.querySelector(".priority").hidden = true;
    page.querySelector("#issue-category").hidden = true;
  }
  if (!rights.has("reset")) page.querySelector("#reset-numbering").hidden = true;
  if (!rights.has("manage")) page.querySelector("#add-counter").hidden = true;
  const reset = page.querySelector("#reset-numbering");
  const resetDialog = document.querySelector("#reset-dialog");
  const confirmReset = resetDialog.querySelector("#confirm-reset");
  const cancelReset = resetDialog.querySelector("#cancel-reset");
  const resetError = resetDialog.querySelector("[role=alert]");
  const nextNumber = page.querySelector("#next-number");
  const resetSuccess = page.querySelector("#reset-success");
  const endQueue = page.querySelector("#reset-queue");
  const endDialog = document.querySelector("#refresh-dialog");
  const confirmQueue = endDialog.querySelector("#confirm-queue-reset");
  const cancelQueue = endDialog.querySelector("#cancel-queue-reset");
  endQueue.hidden = !rights.has("reset");
  let resetSnapshot, resetRevision;
  const editor = document.querySelector("#counter-editor");
  const input = editor.querySelector("#counter-name");
  const cancel = editor.querySelector("#cancel-counter");
  const save = editor.querySelector("#save-counter");
  const editorError = editor.querySelector("#editor-error");
  const add = page.querySelector("#add-counter");
  const issueCategory = page.querySelector("#issue-category");
  const category = editor.querySelector("#counter-category");
  const custom = editor.querySelector("#category-name");
  let categories = [];
  let counts = new Map();
  let previous;
  let writing = false;
  let connected = false;
  let error, editing;

  function updateCategories(queue, force = false) {
    const available = [...new Set(queue.counters.map(c => c.category))];
    if (force || JSON.stringify(available) !== JSON.stringify(categories)) {
      const selected = issueCategory.value;
      const wasSingle = categories.length === 1;
      const removed = selected && !available.includes(selected);
      categories = available;
      const options = available.map(name => new Option(categoryLabel(name), name));
      if (available.length > 1 || removed) options.unshift(new Option(t("Select category"), ""));
      issueCategory.replaceChildren(...options);
      if (available.length > 1 && !wasSingle && available.includes(selected)) {
        issueCategory.value = selected;
      }
    }
    counts = new Map();
    for (const { category } of queue.waiting) {
      counts.set(category, (counts.get(category) || 0) + 1);
    }
    for (const card of section.querySelectorAll("article")) {
      const label = card.dataset.category;
      card.querySelector(".category-tag").textContent = categoryLabel(label);
      card.querySelector(".waiting-count").textContent = t("{count} waiting", { count: counts.get(label) || 0 });
    }
  }

  function displayError() {
    const target = editor.open ? editorError : notice;
    target.hidden = !error;
    target.textContent = error ? t(error) : "";
  }

  function updateReset() {
    reset.disabled = writing || !connected || !previous;
    endQueue.disabled = confirmQueue.disabled = reset.disabled;
    if (!resetDialog.open) return;
    const busy = previous.waiting.length || previous.counters.some(counter => counter.ticket_id);
    const changed = resetSnapshot.series !== previous.numbering.series ||
      resetSnapshot.next_number !== previous.numbering.next_number;
    const reason = busy ? "Close all waiting and active tickets before resetting." :
      changed ? "Ticket numbering changed. Please confirm again." : "";
    const message = t(reason);
    if (resetError.textContent !== message) resetError.textContent = message;
    resetError.hidden = !reason;
    confirmReset.disabled = writing || !connected || Boolean(reason);
    cancelReset.disabled = writing;
  }

  function enableActions() {
    updateReset();
    if (!rights.has("manage")) section.querySelectorAll(".counter-tools").forEach(el => el.hidden = true);
    if (!rights.has("serve")) section.querySelectorAll(".call, .finish, .service-tools").forEach(el => el.hidden = true);
    for (const action of page.querySelectorAll("[data-post]")) {
      const empty = action.matches(".call") && !counts.has(action.closest("article").dataset.category);
      const missing = action.id === "issue" && !issueCategory.value;
      action.disabled = !connected;
      action.setAttribute("aria-disabled", String(writing || !connected || empty || missing));
    }
    save.disabled = writing || !connected;
    add.disabled = writing || !connected;
    issueCategory.disabled = writing || !connected;
    for (const button of section.querySelectorAll(".counter-tools button")) {
      const busy = !button.closest("article").querySelector(".busy").hidden;
      const last = button.dataset.manage === "delete" && previous?.counters.length === 1;
      button.disabled = writing || !connected || busy || last;
      button.title = busy ? t("This counter is busy. Close its ticket first.") :
        last ? t("Keep at least one counter.") : button.getAttribute("aria-label");
    }
  }

  function render(queue) {
    if (JSON.stringify(queue.waiting) !== JSON.stringify(previous?.waiting)) {
      updateWaiting(page, queue.waiting);
    }
    const cards = new Map(Array.from(section.querySelectorAll("article"),
      card => [Number(card.dataset.counter), card]));
    const existing = new Map(previous?.counters.map(counter => [counter.id, counter]));
    let last = section.querySelector("template");
    for (const counter of queue.counters) {
      const old = existing.get(counter.id);
      const card = cards.get(counter.id) || makeCounter(section, counter);
      cards.delete(counter.id);
      if (!old || old.ticket_id !== counter.ticket_id || old.name !== counter.name ||
          old.category !== counter.category) {
        updateCounter(card, counter);
      }
      if (last.nextElementSibling !== card) last.after(card);
      last = card;
    }
    for (const card of cards.values()) {
      if (card.contains(document.activeElement)) add.focus();
      card.remove();
    }
    const missed = page.querySelector("#missed");
    if (JSON.stringify(queue.missed) !== JSON.stringify(previous?.missed)) {
      missed.hidden = !rights.has("serve") || !queue.missed?.length;
      missed.replaceChildren(...(queue.missed || []).map(ticket => {
        const button = document.createElement("button");
        button.dataset.post = "/api/staff/tickets/" + ticket.id + "/restore";
        button.textContent = t("Return {ticket} to queue", {ticket:page.dataset.prefix + ticket.number});
        return button;
      }));
    }
    updateCategories(queue);
    const next = page.dataset.prefix + queue.numbering.next_number;
    if (nextNumber.textContent !== next) nextNumber.textContent = next;
    if (queue.numbering.next_number !== 1) resetSuccess.hidden = true;
    previous = queue;
    enableActions();
  }

  function endDeskSession() {
    // A new sign-in in another tab may belong to a different organization.
    // Remove the old queue and receipt without automatically opening the new one.
    const message = document.createElement("main");
    message.className = "personal panel details";
    message.id = "session-ended";
    message.setAttribute("role", "alert");
    const link = document.createElement("a");
    link.href = "/login";
    link.textContent = t("Session changed. Reload this page to continue.");
    message.append(link);
    document.body.replaceChildren(message);
    link.focus();
  }

  const refresh = watch(page.dataset.queue, {
    options: { headers: { "X-Desk-Session": document.querySelector("input[name=csrf]").value } },
    render,
    unauthorized: endDeskSession,
    connectionChanged(live) {
      connected = live;
      enableActions();
    },
  });

  // A lost response may follow a successful commit. Reconcile with a GET,
  // never by automatically retrying a POST.
  async function submit(button, data) {
    if (writing || !connected || button.getAttribute("aria-disabled") === "true") return;
    writing = true;
    cancel.disabled = button === save;
    let success;
    enableActions();
    error = null;
    displayError();
    const url = button.dataset.post;
    try {
      const response = await fetch(url, {
        method: "POST",
        headers: {
          "X-CSRF-Token": document.querySelector("input[name=csrf]").value,
          ...(data && { "Content-Type": "application/json" }),
        },
        body: JSON.stringify(data),
        signal: AbortSignal.timeout(15000),
      });
      if (response.status === 401 || response.status === 403) return endDeskSession();
      if ([400, 404, 409].includes(response.status)) {
        error = (await response.json()).error;
      } else if (!response.ok) {
        throw new Error("Action failed");
      } else if (button === confirmQueue) {
        success = "Queue reset. Numbering restarted at 1.";
      } else if (button === confirmReset) {
        resetSuccess.hidden = false;
      } else if (button.id === "issue") {
        showReceipt(await response.json());
        page.querySelector("#priority").checked = false;
        if (categories.length > 1) issueCategory.value = "";
      } else if (button === save) {
        if (editing.action === "add") editing.counter = await response.json();
        editor.close();
      }
    } catch {
      error = "Could not confirm the action. Check the queue before trying again.";
    } finally {
      const saved = button === save && !editor.open;
      cancel.disabled = false;
      displayError();
      await refresh({ success });
      writing = false;
      if (button === confirmReset) resetDialog.close();
      enableActions();
      if (button === confirmReset) reset.focus();
      if (button === confirmQueue) endQueue.focus();
      displayError();
      if (button === save && !editor.open && !saved && document.activeElement === document.body) {
        editing.opener.focus();
      }
      if (saved) {
        const target = editing.action !== "delete" &&
          section.querySelector(`[data-counter="${editing.counter.id}"] [data-manage="rename"]`);
        (target || add).focus();
        if (target && editing.action === "add") {
          target.closest("article").scrollIntoView({ block: "nearest" });
        }
      }
    }
  }

  function openEditor(button) {
    const action = button.dataset.manage;
    const counter = previous.counters.find(c => c.id === Number(button.closest("article")?.dataset.counter));
    const removing = action === "delete";
    editing = { action, counter, opener: button };
    let slot = counter?.counter ?? 1;
    if (!counter) {
      for (const entry of previous.counters) {
        if (entry.counter !== slot) break;
        slot++;
      }
    }
    const numbered = t("Counter") + " " + slot;
    const label = counter?.name ? counter.name + " (" + numbered + ")" : numbered;
    editor.querySelector("h2").textContent = t(
      removing ? "Delete counter?" : counter ? "Edit counter" : "Add counter"
    );
    editor.querySelector("#editor-description").textContent = removing
      ? t("Remove {name} from the desk? Past calls will be kept.", { name: label }) : numbered;
    editor.querySelector("#name-field").hidden = removing;
    input.value = counter?.name || "";
    input.placeholder = numbered;
    const labels = new Set(["Normal", "Homeo", ...categories]);
    category.replaceChildren(...Array.from(labels, value => new Option(categoryLabel(value), value)),
      new Option("+ " + t("New category"), ""));
    category.value = counter?.category || "Normal";
    custom.value = "";
    editCategory();
    save.textContent = t(removing ? "Delete counter" : counter ? "Save changes" : "Add counter");
    save.classList.toggle("danger", removing);
    save.dataset.post = section.dataset.url + (counter ? "/" + counter.id + "/" + action : "");
    editorError.hidden = true;
    notice.hidden = true;
    error = null;
    editor.showModal();
    (removing ? cancel : input).focus();
  }

  enableActions();
  function editCategory() {
    custom.required = !category.value;
    editor.querySelector("#custom-category").hidden = Boolean(category.value);
  }
  category.addEventListener("change", () => {
    editCategory();
    if (custom.required) custom.focus();
  });
  issueCategory.addEventListener("change", enableActions);
  page.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (button?.id === "issue") {
      if (!issueCategory.value) return issueCategory.reportValidity();
      submit(button, { run: previous.run, category: issueCategory.value, priority: page.querySelector("#priority").checked });
    } else if (button?.matches(".call")) {
      submit(button, { run: previous.run, category: button.closest("article").dataset.category });
    } else if (button?.dataset.post) {
      if (button.dataset.service === "missed" && !window.confirm(t("Mark this ticket missed and free the counter?"))) return;
      submit(button);
    }
    if (button?.dataset.manage && !button.disabled) openEditor(button);
  });
  endQueue.addEventListener("click", () => {
    resetRevision = previous.revision;
    resetSuccess.hidden = notice.hidden = true;
    endDialog.showModal();
    cancelQueue.focus();
  });
  cancelQueue.addEventListener("click", () => endDialog.close());
  confirmQueue.addEventListener("click", () => {
    endDialog.close();
    submit(confirmQueue, { confirm: true, revision: resetRevision });
  });
  reset.addEventListener("click", () => {
    resetSnapshot = previous.numbering;
    resetSuccess.hidden = true;
    notice.hidden = true;
    resetDialog.showModal();
    updateReset();
    cancelReset.focus();
  });
  cancelReset.addEventListener("click", () => resetDialog.close());
  resetDialog.addEventListener("cancel", event => { if (writing) event.preventDefault(); });
  confirmReset.addEventListener("click", () => {
    submit(confirmReset, { confirm: true, numbering: resetSnapshot });
  });
  cancel.addEventListener("click", () => editor.close());
  editor.addEventListener("close", () => { error = null; });
  editor.addEventListener("cancel", event => { if (cancel.disabled) event.preventDefault(); });
  editor.querySelector("form").addEventListener("submit", event => {
    event.preventDefault();
    const data = { previous: editing.counter?.name, previous_category: editing.counter?.category };
    if (editing.action !== "delete") {
      data.name = input.value.trim() || null;
      data.category = category.value || custom.value.trim();
    }
    submit(save, data);
  });
  document.addEventListener("languagechange", () => {
    if (previous) {
      updateCategories(previous, true);
      updateWaiting(page, previous.waiting);
    }
    enableActions();
    displayError();
    for (const time of page.querySelectorAll("[data-time]")) showTime(time, time.dataset.time);
  });
}
