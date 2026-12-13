const select = (selector) => document.querySelector(selector);

select("[data-refresh]")?.addEventListener("click", () => location.reload());

const clock = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
for (const element of document.querySelectorAll("[data-time]")) {
  const date = new Date(Number(element.dataset.time) * 1000);
  element.dateTime = date.toISOString();
  element.textContent = clock.format(date);
  element.title = date.toLocaleString();
}

function setupDesk() {
  const receipt = select("#receipt");
  const link = select("#link");
  const notice = select("#notice");
  const actions = document.querySelectorAll("[data-post]");

  // Do not retry a write automatically. Its response may have been lost after commit.
  async function submit(button) {
    for (const action of actions) action.disabled = true;
    try {
      const response = await fetch(button.dataset.post, {
        method: "POST",
        headers: { "X-CSRF-Token": select("input[name=csrf]").value },
      });
      if (response.status === 401) {
        location.reload();
        return;
      }
      if (!response.ok) {
        notice.textContent = (await response.json()).error + " Refresh to check the queue.";
        notice.hidden = false;
        return;
      }
      if (button.id === "issue") {
        const ticket = await response.json();
        select("#number").textContent = ticket.number;
        link.value = ticket.link;
        receipt.showModal();
      } else {
        location.reload();
      }
    } catch {
      notice.textContent = "Could not confirm the action. Refresh to check the queue before trying again.";
      notice.hidden = false;
    }
  }

  for (const button of actions) {
    button.addEventListener("click", () => submit(button));
  }
  select("#print").addEventListener("click", () => window.print());
  select("#copy").addEventListener("click", async () => {
    const status = select("#copy-status");
    try {
      await navigator.clipboard.writeText(link.value);
      status.textContent = "Link copied. Share only with this visitor.";
    } catch {
      link.focus();
      link.select();
      status.textContent = "Link selected. Use your device’s Copy command.";
    }
  });
  for (const button of document.querySelectorAll(".dismiss")) {
    button.addEventListener("click", () => receipt.close());
  }
  receipt.addEventListener("close", () => location.reload());
}

async function loadTicket(endpoint) {
  const token = location.hash.slice(1);
  const heading = select("#ticket-number");
  const status = select("#status");
  const message = select("#message");
  const invalid = "This link is invalid or expired. Please ask reception for help.";
  heading.textContent = "Your ticket";
  status.textContent = "Checking ticket…";
  message.textContent = "";
  try {
    if (!/^[\w-]{43}$/.test(token)) {
      status.textContent = "Ticket unavailable";
      message.textContent = invalid;
      return;
    }
    const response = await fetch(endpoint, {
      headers: { Authorization: `Bearer ${token}` },
      credentials: "omit",
      redirect: "error",
    });
    if (!response.ok) {
      status.textContent = "Ticket unavailable";
      message.textContent = response.status === 401 ? invalid : "Please refresh to try again.";
      return;
    }
    const ticket = await response.json();
    heading.textContent = `Ticket ${ticket.number}`;
    if (ticket.status === "called") {
      status.textContent = `Go to Counter ${ticket.counter}`;
      message.textContent = "It’s your turn. Please have your ticket ready.";
    } else if (ticket.status === "closed") {
      status.textContent = "Closed";
      message.textContent = "Your visit at the counter is complete.";
    } else {
      status.textContent = "Waiting";
      message.textContent = "Please take a seat. Refresh to see if it’s your turn.";
    }
  } catch {
    status.textContent = "Couldn’t check your ticket";
    message.textContent = "Check your connection and refresh to try again.";
  }
}

if (select("#issue")) setupDesk();
if (select("[data-ticket]")) {
  window.addEventListener("hashchange", () => location.reload());
  loadTicket(select("[data-ticket]").dataset.ticket);
}
