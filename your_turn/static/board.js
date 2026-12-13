import { translate } from "./language.js";
import { watch } from "./live.js";
import { setupSound } from "./sound.js";

export function setupBoard(board) {
  const speak = setupSound();
  const rows = board.querySelector(".calls");
  const ids = () => Array.from(rows.children, row => Number(row.dataset.id));
  // The HTML snapshot is the baseline. Existing calls are never replayed on
  // reload, language change, reconnect, or when the operator unmutes.
  let latest = Math.max(0, ...ids());

  function render({ calls }) {
    if (ids().join() === calls.map(call => call.call_id).join()) return;
    rows.replaceChildren(...calls.map(call => {
      const row = board.querySelector("template").content.firstElementChild.cloneNode(true);
      row.dataset.id = call.call_id;
      const [ticket, counter] = row.querySelectorAll("b");
      ticket.textContent = call.number;
      counter.textContent = call.counter;
      translate(row);
      return row;
    }));
    board.querySelector(".empty").hidden = calls.length !== 0;
    for (const call of calls.sort((a, b) => a.call_id - b.call_id)) {
      if (call.call_id <= latest) continue;
      latest = call.call_id;
      speak(call);
    }
  }

  watch(board.dataset.board, { render });
}
