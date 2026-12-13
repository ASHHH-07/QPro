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
  function render({ calls }) {
    const previous = numbers();
    if (previous.join() === calls.map(call => call.number).join()) return;
    const active = new Set(previous);
    rows.replaceChildren(...calls.map(call => {
      const row = board.querySelector("template").content.firstElementChild.cloneNode(true);
      row.dataset.number = call.number;
      const [ticket, counter] = row.querySelectorAll("b");
      ticket.textContent = call.number;
      counter.textContent = call.counter;
      const name = row.querySelector(".custom-name");
      name.hidden = !call.counter_name;
      name.textContent = call.counter_name || "";
      translate(row);
      return row;
    }));
    board.querySelector(".empty").hidden = calls.length !== 0;
    for (const call of calls) {
      if (!active.has(call.number)) speak(call);
    }
  }

  watch(board.dataset.board, { render });
}
