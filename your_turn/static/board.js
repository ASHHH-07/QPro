import { translate } from "./language.js";
import { watch } from "./live.js";
import { setupSound } from "./sound.js";

export function setupBoard(board) {
  const speak = setupSound();
  const rows = board.querySelector(".calls");
  // Independent queues can call a lower number after a higher one.
  const numbers = () => Array.from(rows.children, row => Number(row.dataset.number));
  // The HTML snapshot is the baseline. Existing calls are never replayed on
  // reload, language change, reconnect, or when the operator unmutes.
  let lastRepeats = JSON.parse(rows.dataset.repeats || "{}");
  let previousView;
  function render({ calls, repeats = {}, prefix: newPrefix = "" }, headers) {
    // A hidden display may miss the empty queue between two identical numbers.
    const series = headers.get("X-Ticket-Series") || "0";
    const sameSeries = rows.dataset.series === series;
    const previous = numbers();
    if (!initial && sameSeries) {
      for (const call of calls) {
        if (previous.includes(call.number) && repeats[call.number] > (lastRepeats[call.number] || 0)) speak(call);
      }
    }
    lastRepeats = repeats;
    const view = JSON.stringify([series, newPrefix, calls]);
    if (previousView === view) return;
    previousView = view;
    rows.dataset.series = series;
    const active = new Set(sameSeries ? previous : []);
    rows.replaceChildren(...calls.map(call => {
      const row = board.querySelector("template").content.firstElementChild.cloneNode(true);
      row.dataset.number = call.number;
      const [ticket, counter] = row.querySelectorAll("b");
      ticket.textContent = newPrefix + call.number;
      counter.textContent = call.counter;
      const name = row.querySelector(".custom-name");
      name.hidden = !call.counter_name;
      name.textContent = call.counter_name || "";
      translate(row);
      return row;
    }));
    board.querySelector(".empty").hidden = calls.length !== 0;
    for (const call of calls) {
      if (!initial && !active.has(call.number)) speak(call);
    }
  }

  let initial = board.hasAttribute("data-private");
  const key = location.hash.slice(1);
  function unavailable() {
    rows.replaceChildren();
    board.querySelector(".org-logo").hidden = true;
    board.querySelector("#announcement").textContent = "";
    board.querySelector(".empty").hidden = true;
    board.querySelector(".eyebrow").textContent = "";
    const heading = board.querySelector("h1");
    heading.removeAttribute("data-t");
    heading.textContent = "Display unavailable";
  }
  if (initial && !/^(?:local|[0-9a-f]{32})\.[0-9a-f]{64}$/.test(key)) return unavailable();
  window.addEventListener("hashchange", () => location.reload());
  watch(board.dataset.board, {
    options: initial ? { credentials: "omit", headers: { Authorization: "Bearer " + key } }
      : { headers: { "X-Display-Details": "1" } },
    unauthorized: unavailable,
    render(data, headers) {
      if (data.organization) {
        board.querySelector(".eyebrow").textContent = data.organization;
        board.dataset.theme = data.theme;
        board.querySelector("#announcement").textContent = data.announcement || "";
        const logo = board.querySelector(".org-logo");
        logo.hidden = !data.logo;
        if (data.logo && logo.src !== data.logo) logo.src = data.logo;
      }
      render(data, headers);
      initial = false;
    },
  });
}
