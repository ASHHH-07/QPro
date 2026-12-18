# QPro technical instructions

## Stack

Use **Python 3 with Flask**, **SQLite**, and **HTML, CSS, and JavaScript** served by the same app. Use standard Web Push with `pywebpush` in Phase 3. This keeps the prototype in one web project. Start with a three-second refresh interval on active pages. Reserve background phone alerts for Web Push. [Flask quickstart](https://flask.palletsprojects.com/en/stable/quickstart/) · [Python SQLite documentation](https://docs.python.org/3/library/sqlite3.html) · [pywebpush](https://pypi.org/project/pywebpush/)

## Pages and endpoints

| Route | Access | Purpose |
| --- | --- | --- |
| `/clinics` | Owner session | Create and rename clinics, add staff, reset passwords and disable or enable accounts. |
| `/staff` | Staff session | Issue tickets, call next, and close active tickets. |
| `/board` | Public | Display and announce active calls. |
| `/ticket#<private-token>` | Link holder | Load one ticket and manage optional alerts. |
| `GET /api/board` | Public | Return active public ticket numbers and counters only. |
| `GET /api/ticket` | Ticket token | Return that ticket's status, counter, and last update. |
| `GET /api/staff/queue` | Staff session | Return waiting tickets and the active ticket at each counter. |
| `POST /api/staff/tickets` | Staff session | Issue a ticket for a served `category` and return its number, category and private link. |
| `POST /api/staff/queue/reset` | Staff session | Supply the confirmed queue `revision` to close all outstanding tickets and restart numbering. A stale revision returns 409. |
| `POST /api/staff/counters` | Staff session | Create a counter with a public `name` and `category`. Defaults to a numbered name and Normal. |
| `POST /api/staff/counters/<id>/rename` | Staff session | Edit `category` or `name`. Send a null name to restore the numbered label. |
| `POST /api/staff/counters/<id>/delete` | Staff session | Retire an idle counter while keeping its past calls. |
| `POST /api/staff/counters/<id>/call-next` | Staff session | Assign the oldest waiting ticket in this counter’s category. |
| `POST /api/staff/tickets/<id>/close` | Staff session | Close the active ticket and release its counter. |
| `GET /api/ticket/push` | Ticket token | Return the VAPID public key and the alert language for this browser if subscribed. |
| `PUT /api/ticket/push` and `DELETE /api/ticket/push` | Ticket token | Save or remove Web Push alert details for the ticket. |

Use a sign-in page to establish the staff session. Protect staff actions against cross-site requests and validate inputs on the server. Generate ticket tokens using a cryptographically secure random generator. Read the token from the URL fragment on the ticket page and send it in the `Authorization` header when requesting ticket data. Store its hash and reject expired tokens. Keep tokens, request authorization headers, and push details out of logs. Serve private ticket responses with `Cache-Control: no-store`.

## Clinic accounts

Set `YOUR_TURN_OWNER_PASSWORD` to a separate strong random secret in the service environment to enable the `owner` account. Leave it unset to disable management. Rotate this secret through the same environment. Restart the service after changes. Staff credentials never grant owner access. Old single-login sessions require a fresh sign-in after upgrading.

The original `staff` account uses its configured password until the owner changes it on the management page. After a change, the stored hash takes precedence over the original environment variable or file. New staff passwords use Werkzeug password hashes. Resetting or disabling an account invalidates existing sessions at the next request. Each staff username belongs to one clinic. Use separate browser profiles to operate different clinics simultaneously.

The original queue database holds the clinic directory and staff accounts alongside its existing queue. Each new clinic gets a sibling `clinic-<key>.sqlite3` file. Preserve the entire data directory and credentials together. For a consistent offline backup stop the service before copying. Run `init-db` after upgrading locally. Hosted startup prepares all registered queues automatically.

The original board and ticket URLs remain valid. Other clinics use `/board/<key>`, `/api/board/<key>`, `/ticket/<key>#<token>`, `/api/ticket/<key>` and `/api/ticket/<key>/push`. The key identifies a public board. Private tickets still require a matching bearer token. Staff endpoints always resolve the clinic from the signed-in account. The single sender checks each clinic and includes its public board key in notifications for additional clinics.

Run `python -m tests.browser_clinics` for the isolated HTTPS owner and two-clinic rehearsal.

## Data and queue rules

- Each counter serves one category. Staff can choose Normal, Homeo or a custom label up to 32 characters. Current counters determine the list for ticket issue. Duplicate category names share one queue after whitespace and case normalization. The last serving counter cannot be removed or reassigned while its category has waiting tickets.
- A ticket keeps its category when counters change. The private page and ticket receipt show it. The public board and phone notifications omit it. Each call request from the desk includes the expected category so a stale page cannot call a different queue.

- The staff queue returns the stable counter `id`, displayed `counter` number and optional `name`. Use the stable ID in staff routes. New counters take the lowest unused positive number. Deleting a counter clears its slot without reusing the ID. A stale tab cannot call the replacement by accident.
- Public calls include `number`, `counter` and, when set, `counter_name`. The private page and push use the same destination. Custom labels are displayed as entered. Names must be unique among current counters, fit in 32 characters and avoid automatic numbered labels. Staff changes use the same CSRF checks and serialized writes as ticket actions. A busy counter cannot be renamed or removed. The last counter cannot be removed.

- Store `counters`, `tickets`, and `calls` in SQLite. A ticket has an increasing public number, an internal ID, a token hash, timestamps, and one status from `waiting`, `called`, and `closed`. A call links one ticket with a counter and has its own increasing call ID.
- In one write transaction, verify the counter is free, select the oldest waiting ticket with the same category by issue order, change its status, and record its call. Enforce one active ticket per counter. Treat an already busy counter or an empty queue as a normal outcome and show staff what happened. [SQLite transactions](https://www.sqlite.org/lang_transaction.html)
- The server keeps the official status. Ticket numbers are unique across categories. The board receives active calls in call order and announces numbers absent from its previous snapshot. This handles a lower number called after a higher one without replaying existing calls. The personal page uses visible text and a live region for changes. [W3C status messages](https://www.w3.org/WAI/WCAG22/Understanding/status-messages.html)
- A subscription belongs to a ticket and browser endpoint. The call transaction creates at most one `pending_alerts` row per call and subscription. Closing a ticket or turning off alerts deletes the relevant subscriptions and cascades to pending alerts.

## Phase 3 Web Push

Run `init-db` after upgrading from Phase 2. It adds the two tables without clearing tickets. The first app startup generates `instance/vapid.pem`. Keep this file private and stable across restarts. To supply your own P-256 key, set `YOUR_TURN_VAPID_KEY_FILE` to its PEM path in both processes. Set `YOUR_TURN_VAPID_SUBJECT` to a monitored `mailto:` contact for the sender. The local default is a demo placeholder.

Run the sender alongside Flask from the same checkout in a second terminal.

```powershell
.\.venv\Scripts\python.exe -m flask --app your_turn send-alerts
```

- The browser registers a service worker scoped to `/ticket` and requests permission only on a tap. GET accepts an optional `X-Subscription-ID` containing the SHA-256 hex digest of the current endpoint. PUT accepts the browser subscription JSON with an extra `language` field (`en`, `hi`, `ml`, `ta`, `kn`, `te`, `mr`, `bn`, `fr`, `de`, `es`, `pt`, `it` or `ar`). A language change uses `If-Match: *` to update an existing subscription only. DELETE takes JSON containing `endpoint`. Removing one ticket leaves other tickets on the same browser untouched.
- The sender checks for jobs every second, including after restarts. It removes expired subscriptions using the earlier of browser expiry and ticket expiry. Only supported Google FCM, Mozilla and Apple Web Push URLs are accepted. Redirects are disabled. Provider responses 404 and 410 retire that subscription.
- The sender claims a job before network I/O and makes one attempt with a five-second network timeout. Alerts expire 60 seconds after the call or sooner if the subscription expires. A crash after claiming or a provider failure can lose that alert. Closing or opting out cannot recall a notification already in flight. The board and live page continue independently.
- Notifications contain the ticket number and counter in the chosen language. Tapping opens the public board. The manifest launches `/ticket` without credentials, so the visitor can paste their original private link in the installed app. The worker does not cache pages or store tokens. [MDN Push API](https://developer.mozilla.org/en-US/docs/Web/API/Push_API) · [pywebpush](https://pypi.org/project/pywebpush/)

## Local setup

Run `init-db` when upgrading an existing local database. It adds missing counter fields, assigns existing records to Normal and upgrades the subscription language constraint while preserving pending alerts. Only a new queue gets the two default counters. Hosted startup performs this step automatically. Run these commands in PowerShell from the project root.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app your_turn init-db
.\.venv\Scripts\python.exe -m flask --app your_turn run
```

Open `http://127.0.0.1:5000/staff` and `/board` in separate windows. The development username is `staff`. Use `Get-Content .\instance\staff-password.txt` to read the generated password locally. Set `YOUR_TURN_STAFF_PASSWORD` and `YOUR_TURN_SECRET_KEY` before starting Flask to override the local credentials. Do not share or commit them. Only loopback hosts are accepted by default.

## Phase 1 behavior

- The database is `instance/queue.sqlite3`. Timestamps use Unix seconds. Ticket numbers increase across restarts. SQLite serializes writes with `BEGIN IMMEDIATE`. A partial unique index prevents two open calls at the same counter.
- Schema version 3 makes ticket numbers unique per queue run. Run `init-db` when upgrading a local development database. The hosted launcher upgrades on startup. A confirmed staff reset closes outstanding calls and tickets, clears subscriptions and pending alerts, and advances the run in one transaction. Internal IDs and historical links stay distinct. The board uses the `X-Queue-Run` response header to recognize a reused number even when it missed the empty queue between runs.
- The sign-in form and staff actions require a session CSRF token. Staff JavaScript submits it as `X-CSRF-Token`. An empty queue, busy counter or stale close returns HTTP 409. Refresh the desk before retrying an uncertain action.
- The private URL fragment is displayed once. The browser sends it as a bearer token to `GET /api/ticket`. SQLite stores only a SHA-256 digest. The link stays usable for 24 hours from issue, including after closure. Expiry leaves the staff queue unchanged. If a link is lost, the visitor can still follow their public number on the board.

## Phase 2 behavior

- Visible pages fetch a snapshot every three seconds. Hidden pages suspend polling. Returning to the page or reconnecting starts a fresh read. The room display and visitor refresh buttons only read data. Staff **Refresh** opens a separate **Reset queue** confirmation. A failed read leaves the last snapshot visible with a warning. Staff writes stay disabled until a successful read. The browser never retries a write automatically.
- The desk HTML starts with ticket and counter controls disabled. The first successful queue read populates the category selector and enables eligible actions. A rejected counter save releases **Cancel** and Escape immediately. The desk still blocks further writes until the queue refresh finishes successfully.
- The first supported entry in the browser’s language list sets the initial language. Region tags such as ml-IN resolve to ml. English is the fallback. Each page remembers an override locally until the visitor chooses Automatic. The browser stores no ticket tokens in language preferences.
- Use Tab and Shift+Tab to move between controls, arrow keys to choose a language, Enter or Space to press a button and Escape to close a receipt. The personal status region announces the ticket number and call together. Unchanged polls leave that region untouched.
- Select **Enable sound** after opening the board. Only new active calls observed while sound is on are announced. Existing calls are shown silently on initial load. Calls arriving together play in call order. Muting stops playback and leaves the numbers visible. Keep the board visible during the demo.
- Web Audio plays bundled prompts for all 14 languages from `your_turn/static/audio/`. Ticket numbers are spoken digit by digit. Counters 1 and 2 use complete directions. Higher numbers use direction and digit clips. Custom names remain visible alongside the spoken number. To regenerate the audio after editing the prompts, install `espeakng-loader==0.2.4` and run `python tools/build_prompts.py` in the same environment. The running app needs no speech generator.

### Adding another language

Add the code and native label to `LANGUAGES` in the app factory. Supply a UTF-8 file in `your_turn/static/locales/` with the keys and placeholders from `hi.json`. The page and sender share this translation file. Update the SQLite language constraint and migrate existing databases. Supply the corresponding digit and direction audio and check word order in `sound.js`. Test the desk, board, private page, notifications and screen reader announcements with a speaker of the language.

## QR demo

Segno renders the private URL directly into the staff issue response as a PNG. The QR and link contain the same credential and are excluded from the printed ticket. A scan of a loopback URL points back at the scanning device.

For a second device on an isolated, trusted demo network, use fictional data and a temporary development password. Replace the example address with the demo computer's private IPv4 address. Run this in place of the normal local server command.

```powershell
$env:YOUR_TURN_DEMO_HOST = "192.168.1.20"
.\.venv\Scripts\python.exe -m flask --app your_turn run --host $env:YOUR_TURN_DEMO_HOST
```

Open the desk using that address, for example `http://192.168.1.20:5000/staff`, before issuing a ticket. Scan from the same network. Plain HTTP on a LAN supports the live page only. Keep the development server off public networks. Stop with Ctrl+C and clear the setting with `Remove-Item Env:YOUR_TURN_DEMO_HOST` before returning to loopback.

## Phone tests

For an HTTPS test on a private LAN, use a certificate trusted by both devices with the demo computer's LAN IP in its subject alternative names. Substitute the actual address and certificate paths. Keep the private key outside version control. Run the sender as above.

```powershell
$env:YOUR_TURN_DEMO_HOST = "192.168.1.20"
.\.venv\Scripts\python.exe -m flask --app your_turn run --host $env:YOUR_TURN_DEMO_HOST --cert .\instance\demo.crt --key .\instance\demo.key
```

Open `https://192.168.1.20:5000/staff` using the same address and issue new fictional tickets. Verify that the phone trusts the certificate before scanning. A browser warning can prevent service worker registration. The automated HTTPS test below creates its own temporary certificate and trusts its key only in the isolated test browser.

For Android development with a single authorized USB device or emulator, another option is `adb reverse tcp:5000 tcp:5000` with the default local server. Use `http://127.0.0.1:5000/staff` on the computer and open the resulting link in Android Chrome. The forwarded loopback origin supports push without exposing the server to the LAN. Remove the forward with `adb reverse --remove tcp:5000` afterwards.

1. Enable **Notify me when it's my turn** on a waiting ticket. Confirm that alerts are on. Open a different ticket on a second device.
2. Switch to another app on the first device. Call the first ticket at Counter 2. Check for one notification with the matching number and counter and none on the other device.
3. On a separate ticket, try **Turn off alerts**. Then use a fresh permission context to deny alerts. In both cases, confirm the live page and board still show the call.
4. On iPhone or iPad, copy the private link in Safari. Choose **Share → Add to Home Screen**. Open QPro from its icon, paste the link, select **Open ticket** and enable alerts. Repeat the background check. [Apple WebKit guide](https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/)

## Phase 4 deployment

Each deployment runs one [Waitress server](https://flask.palletsprojects.com/en/stable/deploying/waitress/) with an alert sender in a background thread. The server initializes the schema on startup. Run one instance per data directory and leave the separate development sender off for this queue. Use only fictional tickets.

### Railway

The `QPro` project runs the `qpro` service in `production`. The root Dockerfile starts `python -m your_turn.serve`. On Railway the launcher listens on the assigned `PORT`, accepts only the forwarded scheme from the edge, and checks the exact HTTPS origin. The readiness path is `/healthz`. The special Railway probe host can only use that endpoint. Local and Caddy deployments retain their loopback listener.

1. Keep one replica and the persistent volume mounted at `/data`. Set `YOUR_TURN_DATA_DIR=/data`. The launcher refuses to start without a Railway volume. The volume holds the SQLite database, generated session secret and VAPID private key. Keep it attached across releases.
2. Set `YOUR_TURN_PUBLIC_ORIGIN` to the exact HTTPS origin without a trailing slash or let the launcher use `RAILWAY_PUBLIC_DOMAIN`. Set `YOUR_TURN_STAFF_PASSWORD` privately and `YOUR_TURN_VAPID_SUBJECT` to a contact URI. Keep credentials out of Git, logs and issue reports.
3. The production service follows `main` in `ASHHH-07/QPro`. Test changes locally before pushing or merging to that branch. A push can trigger a deployment even when only documentation changes. Keep experiments on a separate branch.
4. Verify the commit and build status in Railway's Deployments tab. On the deployment PC the CLI is `.venv/railway/node_modules/@railway/cli/bin/railway.exe`. Use `railway status` to check the linked project and `railway service status --service qpro` to check the deployment. If a push fails to trigger a build, check the [GitHub integration requirements](https://docs.railway.com/deployments/github-autodeploys) before deploying manually.
5. Check `/healthz`, `/api/board`, signed-out access and the [phone rehearsal](DEMO.md). The single mounted volume can cause brief downtime on redeploy. Check usage and remaining credits in Railway. The trial and [Free plan](https://docs.railway.com/pricing/free-plan) have different idle behavior.

### Temporary Cloudflare demo

Use the [Cloudflare Quick Tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) for a short rehearsal. It gives this PC a temporary public HTTPS address. Anyone with the link can see the board and staff login. Sign-in is required for the staff queue and writes. Keep the PC awake and online. The link changes each time the tunnel starts.

Install the Python requirements from [local setup](#local-setup). Put the official [cloudflared client](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/) on PATH or in `.venv\cloudflared.exe`. From the repository root, start the demo only if it is stopped.

```powershell
.\.venv\Scripts\python.exe -m your_turn.demo
```

Use another PowerShell window for the following checks. The first command shows the public address. The second shows the staff password locally. Keep it off the projector and out of chat.

```powershell
Get-Content .\instance\demo\url.txt
Get-Content .\instance\demo\staff-password.txt
```

Append `/staff` for reception or `/board` for the display. Sign in as `staff`. Issue fresh tickets using the current address and follow the [demo rehearsal](DEMO.md). Stop with Ctrl+C in the launch window or run the following command for a background demo.

```powershell
.\.venv\Scripts\python.exe -m your_turn.demo --stop
```

The launcher reserves `127.0.0.1:8808` before opening the tunnel. It removes `url.txt` on normal shutdown. The database, session key, VAPID key and staff password stay in the ignored `instance/demo/` directory. A new URL cannot reopen the old origin's browser subscription. Close outstanding demo calls before stopping and issue fresh tickets after a restart. If startup fails, inspect `instance/demo/tunnel.log` privately.

### Stable domain with Caddy

Use a host with persistent local storage, a DNS name pointing to it and ports 80 and 443 available for [Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https). Install Caddy and the Python requirements on that host. Replace the example values with the real hostname, persistent directory and contact. Use the same environment settings in both terminals or service definitions.

```powershell
$env:YOUR_TURN_PUBLIC_ORIGIN = "https://queue.example.org"
$env:YOUR_TURN_DATA_DIR = "D:\QProData"
$env:YOUR_TURN_VAPID_SUBJECT = "mailto:operator@example.org"
$env:YOUR_TURN_BIND = "0.0.0.0"
```

Start `.\.venv\Scripts\python.exe -m your_turn.serve` in one terminal and `caddy run --config Caddyfile` in the other. Keep both services running. The [Caddyfile](Caddyfile) defaults to loopback unless you set the external bind address. The origin must have no trailing slash. The app accepts the configured HTTPS host and port only. Waitress trusts the scheme header from the same-machine proxy and ignores forwarded host overrides. Use the explicit HTTPS URL.

The default data directory for this option is `instance/hosted/`. Protect that directory and back it up privately along with the proxy certificate storage. For managed credentials set `YOUR_TURN_SECRET_KEY`, `YOUR_TURN_STAFF_PASSWORD` and `YOUR_TURN_VAPID_KEY_FILE` in the application service environment. Otherwise the app generates local credentials in its data directory. Keep these values stable across restarts. Check `/api/board` and sign in at `/staff` before issuing tickets.

## Verify locally

Run the dependency check and the API, persistence and concurrency tests with the runtime requirements installed.

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -v
```

The browser check uses an installed Google Chrome and Playwright. It exercises the live workflow in separate pages and visitor contexts, decodes the rendered QR, checks keyboard focus and the accessibility tree, and verifies Web Audio playback and recovery from interruptions. The clipboard and visibility events are simulated. Both suites use temporary databases.

```powershell
.\.venv\Scripts\python.exe -m pip install -r tests/requirements.txt
.\.venv\Scripts\python.exe -m tests.browser_smoke
.\.venv\Scripts\python.exe -m tests.browser_push
.\.venv\Scripts\python.exe -m tests.browser_counters
.\.venv\Scripts\python.exe -m tests.browser_categories
```

The counter test checks the initial **Issue ticket** state before JavaScript runs. It also holds the queue response after a duplicate name is rejected, verifies that Escape closes the editor while writes remain blocked, then releases the response and issues Ticket 1. The push and restart tests issue a ticket directly after sign-in.

The HTTPS push test simulates permission, browser subscriptions and a push event. It verifies the registered worker's notification content, opt-in, opt-out, reloads, Hindi settings, denial and live fallback. The backend tests also exercise real payload encryption and VAPID signing with the network request intercepted.

For the additional accessibility regression check, use Node.js 20 or newer with the browser test environment. The test loads local copies of axe and Guidepup Virtual Screen Reader in Chrome and checks the English and Hindi announcements. No test scripts are served by the running app.

```powershell
npm.cmd install --prefix .venv/a11y --ignore-scripts --no-audit --no-fund @guidepup/virtual-screen-reader@0.33.0 axe-core@4.14.1
.\.venv\Scripts\python.exe -m tests.accessibility
```

For a manual assistive technology check, open a waiting ticket with a screen reader running. Focus **Refresh status** and call the ticket from a second window. Listen for the ticket and counter together, then leave it open through two polls to confirm silence. Close it and listen for the final status. Repeat in Hindi with a compatible screen reader voice.

For a complete local HTTPS rehearsal, install Caddy on PATH or in `.venv/caddy/` and run the command below. It starts Caddy, Waitress and the sender on temporary loopback ports, uses a disposable certificate and database, runs the Chrome workflow, restarts the server mid-call and verifies the desk session and private link. The test leaves the system trust store unchanged.

```powershell
.\.venv\Scripts\python.exe -m tests.rehearsal
```
