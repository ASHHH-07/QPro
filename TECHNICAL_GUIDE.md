# Your Turn technical instructions

## Proposed stack

Use **Python 3 with Flask**, **SQLite**, and **HTML, CSS, and JavaScript** served by the same app. Use standard Web Push with `pywebpush` in Phase 3. This keeps the prototype in one web project. Start with a three-second refresh interval on active pages. Reserve background phone alerts for Web Push. [Flask quickstart](https://flask.palletsprojects.com/en/stable/quickstart/) · [Python SQLite documentation](https://docs.python.org/3/library/sqlite3.html) · [pywebpush](https://pypi.org/project/pywebpush/)

## Pages and endpoints

| Route | Access | Purpose |
| --- | --- | --- |
| `/staff` | Staff session | Issue tickets, call next, and close active tickets. |
| `/board` | Public | Display and announce active calls. |
| `/ticket#<private-token>` | Link holder | Load one ticket and manage optional alerts. |
| `GET /api/board` | Public | Return active ticket numbers, counters, and recent call IDs needed by the display. |
| `GET /api/ticket` | Ticket token | Return that ticket's status, counter, and last update. |
| `GET /api/staff/queue` | Staff session | Return waiting tickets and the active ticket at each counter. |
| `POST /api/staff/tickets` | Staff session | Issue a ticket and return its public number and private link. |
| `POST /api/staff/counters/<id>/call-next` | Staff session | Assign the oldest waiting ticket to a free counter. |
| `POST /api/staff/tickets/<id>/close` | Staff session | Close the active ticket and release its counter. |
| `PUT /api/ticket/push` and `DELETE /api/ticket/push` | Ticket token | Save or remove Web Push alert details for the ticket. |

Use a sign-in page to establish the staff session. Protect staff actions against cross-site requests and validate inputs on the server. Generate ticket tokens using a cryptographically secure random generator. Read the token from the URL fragment on the ticket page and send it in the `Authorization` header when requesting ticket data. Store its hash and reject expired tokens. Keep tokens, request authorization headers, and push details out of logs. Serve private ticket responses with `Cache-Control: no-store`.

## Data and queue rules

- Store `counters`, `tickets`, and `calls` in SQLite. A ticket has an increasing public number, an internal ID, a token hash, timestamps, and one status from `waiting`, `called`, and `closed`. A call links one ticket with a counter and has its own increasing call ID.
- In one write transaction, verify the counter is free, select the oldest waiting ticket by issue order, change its status, and record its call. Enforce one active ticket per counter. Treat an already busy counter or an empty queue as a normal outcome and show staff what happened. [SQLite transactions](https://www.sqlite.org/lang_transaction.html)
- Let the server keep the official status. The room display renders all active calls and uses call IDs to announce new calls once per display session. On initial load, render existing calls without replaying old audio. Use visible text and a live region for changes on the personal page. [W3C status messages](https://www.w3.org/WAI/WCAG22/Understanding/status-messages.html)
- Add `push_subscriptions` and a table of pending alerts in Phase 3. Tie subscriptions and the chosen alert language to individual tickets, and put at most one pending alert per call and subscription. Store the pending alert with the call transaction. A background sender processes it after commit so the staff request can finish independently of delivery. Keep alerts short-lived, discard pending alerts once their ticket closes, and remove expired subscriptions.

## Web Push setup for Phase 3

1. Serve the site on HTTPS for phone tests. Register a service worker and supply an installable manifest with an app name, icons, and standalone display. Add a button that asks for notification permission after a patient taps it. On iPhone, direct visitors to **Add to Home Screen** before enabling alerts. [Apple WebKit guide](https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/)
2. Generate a VAPID key pair for identifying the sender. The browser receives the public key and submits its push subscription through the authenticated ticket endpoint. Keep the private key on the server. Validate provider endpoints and limit outbound push requests to supported push providers. [MDN Push API](https://developer.mozilla.org/en-US/docs/Web/API/Push_API) · [pywebpush](https://pypi.org/project/pywebpush/)
3. Send a short translated message such as **Ticket 24 — go to Counter 2**. The service worker displays it as a phone notification. If a visitor denies permission, their ticket page continues to show the live status. Store only the information needed to deliver the alert and discard it when the ticket closes or expires.

## Local setup once Phase 1 is implemented

Have the implementation provide a `your_turn` Flask package, a `requirements.txt`, and an `init-db` command that creates the schema and seeds both counters safely when run again. From the project root in PowerShell, run:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app your_turn init-db
.\.venv\Scripts\python.exe -m flask --app your_turn run
```

Open `http://127.0.0.1:5000/staff` and `/board` in separate tabs. Sign in using the demo credentials configured for your local instance, then open the private link from **Issue ticket** in a third tab. Use localhost for the three-tab development demo and an HTTPS deployment for phone testing. Run the deployed demo with a production WSGI server and keep the database on persistent storage. [Flask deployment guide](https://flask.palletsprojects.com/en/stable/deploying/)
