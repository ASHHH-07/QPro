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

## Local setup

The `your_turn` Flask package provides an `init-db` command that creates the schema and seeds both counters safely when run again. Run these commands in PowerShell from the project root.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app your_turn init-db
.\.venv\Scripts\python.exe -m flask --app your_turn run
```

Open `http://127.0.0.1:5000/staff` and `/board` in separate windows. The development username is `staff`. Use `Get-Content .\instance\staff-password.txt` to read the generated password locally. Set `YOUR_TURN_STAFF_PASSWORD` and `YOUR_TURN_SECRET_KEY` before starting Flask to override the local credentials. Do not share or commit them. Only loopback hosts are accepted by default.

## Phase 1 behavior

- The database is `instance/queue.sqlite3`. Timestamps use Unix seconds. Ticket numbers increase across restarts. SQLite serializes writes with `BEGIN IMMEDIATE`. A partial unique index prevents two open calls at the same counter.
- The sign-in form and staff actions require a session CSRF token. Staff JavaScript submits it as `X-CSRF-Token`. An empty queue, busy counter or stale close returns HTTP 409. Refresh the desk before retrying an uncertain action.
- The private URL fragment is displayed once. The browser sends it as a bearer token to `GET /api/ticket`. SQLite stores only a SHA-256 digest. The link stays usable for 24 hours from issue, including after closure. Expiry leaves the staff queue unchanged. If a link is lost, the visitor can still follow their public number on the board.

## Phase 2 behavior

- Visible pages fetch a snapshot every three seconds. Hidden pages suspend polling. Returning to the page, reconnecting, or pressing **Refresh** starts a fresh read immediately. A failed read leaves the last snapshot visible with a warning. Staff writes stay disabled until a successful read. The browser never retries a write automatically.
- Choose English or Hindi on the desk, display or private ticket. Each remembers its own language locally. The browser stores no ticket tokens in language preferences.
- Use Tab and Shift+Tab to move between controls, arrow keys to choose a language, Enter or Space to press a button and Escape to close a receipt. The personal status region announces the ticket number and call together. Unchanged polls leave that region untouched.
- Select **Enable sound** after opening the board. Only new active calls observed while sound is on are announced. Existing calls are shown silently on initial load. Calls arriving together play in call ID order. Muting stops playback and leaves the numbers visible. Keep the board visible during the demo.
- Web Audio plays bundled English and Hindi prompts from `your_turn/static/audio/`. Ticket numbers are spoken digit by digit. The two counter directions match the seeded counters. To regenerate the audio after editing the prompts, install `espeakng-loader==0.2.4` and run `python tools/build_prompts.py` in the same environment. The running app needs no speech generator.

## QR demo

Segno renders the private URL directly into the staff issue response as a PNG. The QR and link contain the same credential and are excluded from the printed ticket. A scan of a loopback URL points back at the scanning device.

For a second device on an isolated, trusted demo network, use fictional data and a temporary development password. Replace the example address with the demo computer's private IPv4 address. Run this in place of the normal local server command.

```powershell
$env:YOUR_TURN_DEMO_HOST = "192.168.1.20"
.\.venv\Scripts\python.exe -m flask --app your_turn run --host $env:YOUR_TURN_DEMO_HOST
```

Open the desk using that address, for example `http://192.168.1.20:5000/staff`, before issuing a ticket. Scan from the same network. The development server uses plain HTTP. Keep it off public networks. Stop with Ctrl+C and clear the setting with `Remove-Item Env:YOUR_TURN_DEMO_HOST` before returning to loopback. HTTPS hosting and phone notifications are outside Phase 2.

## Verify locally

Run the API, persistence and concurrency tests with the runtime requirements installed.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

The browser check uses an installed Google Chrome and Playwright. It exercises the live workflow in separate pages and visitor contexts, decodes the rendered QR, checks keyboard focus and the accessibility tree, and verifies Web Audio playback and recovery from interruptions. The clipboard and visibility events are simulated. Both suites use temporary databases.

```powershell
.\.venv\Scripts\python.exe -m pip install -r tests/requirements.txt
.\.venv\Scripts\python.exe -m tests.browser_smoke
```

For the additional accessibility regression check, use Node.js 20 or newer with the browser test environment. The test loads local copies of axe and Guidepup Virtual Screen Reader in Chrome and checks the English and Hindi announcements. No test scripts are served by the running app.

```powershell
npm.cmd install --prefix .venv/a11y --ignore-scripts --no-audit --no-fund @guidepup/virtual-screen-reader@0.33.0 axe-core@4.14.1
.\.venv\Scripts\python.exe -m tests.accessibility
```

For a manual assistive technology check, open a waiting ticket with a screen reader running. Focus **Refresh status** and call the ticket from a second window. Listen for the ticket and counter together, then leave it open through two polls to confirm silence. Close it and listen for the final status. Repeat in Hindi with a compatible screen reader voice.

For the later phone demo, use HTTPS, a production WSGI server and persistent storage. [Flask deployment guide](https://flask.palletsprojects.com/en/stable/deploying/)
