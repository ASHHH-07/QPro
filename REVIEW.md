# QPro product review

## Test without affecting your original queue

Open [the local review app](http://127.0.0.1:5055/login). Read the generated sign-ins privately in `instance/review/logins.txt`. It contains initial credentials for this computer only. Use separate browser profiles for simultaneous accounts. This preview has its own session cookie, fictional data directory, sample INR prices and no background notification sender.

To start the preview again from the project directory, run `.\.venv\Scripts\python.exe -m your_turn.review`. The preview persists between runs and creates sample records only on the first launch. The [original desk](http://127.0.0.1:5000/login) uses the separate accounts in [WORKSPACES.md](WORKSPACES.md).

| Code | Username | Suggested check |
|---|---|---|
| `north` | `admin` | Open Reports → Last 30 days. Compare the PDF and Excel downloads. Check Workspace for QR check-in and branch setup. |
| `north` | `staff` | Call a visitor, recall the number or mark them missed. Return a missed visit to the current series before resetting. |
| `south` | `admin` or `staff` | Verify the South Bank queue stays unchanged when the North Point desk operates. |
| `platform` | `superadmin` | Review the fictional registration under Business. Inspect plans, generate a sample invoice and respond to requests. |

### Visitor walkthrough

1. Open [North Point check-in](http://127.0.0.1:5055/join/north) on the same computer. Choose Normal. The private ticket shows people ahead and, when enough history exists, a wait estimate.
2. At the North Point desk, open Room display, enable sound and call visitors at Reception. Priority tickets are served before ordinary tickets in the same category. Within each group the oldest ticket goes first.
3. Try **Recall**, **Mark missed** and **Return to queue**. Missed numbers can return until a reset. A visitor can cancel while waiting, or rate a completed visit once. The estimate uses up to 30 prior completed visits for the category and the current number of counters. It is approximate.
4. Close the visit. Check today's report. The report uses the workspace time zone and groups visits by issue date. Waiting and service averages include served visits. Staff attribution refers to the person who called the ticket. Older records can lack attribution. Excel preserves non-Latin labels if the PDF viewer or PDF font cannot display them.

### Administration

- **Account → Security** enables authenticator codes and one-use recovery. Store the recovery code offline. Finish setup within 10 minutes in the same browser session. Use a fresh 30-second code for sign-in, security changes and password changes. Switching branches and completing security changes invalidate the previous session cookie. Forgot password consumes the saved recovery code, ends all sessions and removes the old authenticator. Immediately enroll again. A lost owner password and lost recovery code together require operator-led recovery outside the web app.
- **Team** assigns staff permissions for issue, service, counter management and reset. The original administrator can invite delegated administrators. Changing permissions or resetting access ends affected sessions. An owner cannot be replaced from the Super Admin console.
- **Workspace** controls public name, logo, display message and theme, ticket prefix, time zone, hours, holidays, self-service, retention and optional daily rollover. Prefixes are visual. Spoken calls and push alerts use numeric identifiers. Self-service is off until enabled. Hours govern visitor signups, leaving the desk usable outside those hours. Automatic numbering resets on the next desk refresh or issue after the date changes and the queue is empty. Existing service continues across midnight.
- **Branches** have unique codes, separate teams and isolated operational databases. A main organization admin can switch into a branch and back. Refresh other tabs after switching. A branch can have its own administrator. The platform manages the parent subscription only.
- **Reports** offers 1, 7 and 30-day shortcuts, a custom range up to 366 days, visit history, feedback scores, peak hour, desk activity and PDF/XLSX downloads. Keep exports private. **Workspace → Data management** permanently removes eligible records. At least the latest 24 hours and all active visits remain protected.
- **Business** handles organization requests, plan duration, seat and branch limits, renewals, service invoices, revenue totals and support. Approval is manual. Verify contacts and provide setup codes privately. The registration form does not send email. Platform staff see only business data that is entered there. Keep visitor and confidential operational information out of support requests.
- Newly provisioned organizations get the trial period configured in Business, initially 30 days. Existing installations retain access with no expiry until assigned. Expiry blocks new tickets while existing visitors can be served. Suspension also blocks sign-ins, links and alerts and ends staff sessions. Plan changes control new seat and branch allocations. They do not remove existing users or change existing invoices. A paid renewal credits the specified duration once.

## Review the integrated features

- Sign in as Super Admin and open **Organizations → Manage** for a fictional organization. Change its name and check that its code stays fixed. A custom public title set in **Workspace** still takes precedence on visitor screens.
- With two desks in one fictional organization, open **Reset queue** on the first desk. Issue a ticket on the other, then confirm on the first. Expect a warning and the new ticket to remain. Reopen the dialog and cancel, then try a confirmed reset. The next ticket should be 1 with the existing prefix. Check the other organization's queue is unchanged. **Reset numbering** still requires an empty queue.
- Run `python -m tests.browser_clinics` for a separate temporary conversion of two clinics. It checks old printed links, organization renaming, competing desks, a fresh reset and reuse of Ticket 1. See [clinic migration](CLINIC_UPGRADE.md) before planning any hosted upgrade.

## Release and operations

Run these checks from the repository root using Python 3.11 or newer and a virtual environment. Browser checks require Chrome. The optional axe and screen-reader setup is in the [technical guide](TECHNICAL_GUIDE.md).

```powershell
.\.venv\Scripts\python.exe -m pip install -r tests/requirements.txt
.\.venv\Scripts\python.exe -m your_turn.release
.\.venv\Scripts\python.exe -m tests.browser_product
.\.venv\Scripts\python.exe -m tests.browser_organizations
.\.venv\Scripts\python.exe -m tests.rehearsal
```

The release command checks dependency compatibility and runs the backend suite. To repeat the browser checks for existing desk functions, run each of `tests.browser_smoke`, `tests.browser_reset`, `tests.browser_push`, `tests.browser_counters`, `tests.browser_categories` and `tests.accessibility` with the same Python interpreter and `-m`. Concurrency checks cover 40 issues using eight threads across two queues, then 160 issues, private reads, calls and closes across four queues. The latter also verifies a backup taken during service. These checks cover correctness under concurrent use. Size the actual host using a representative peak workload. SQLite remains per workspace on one persistent server. Reassess PostgreSQL before horizontal scaling or if measured writer contention warrants it. No production throughput is guaranteed.

For an approved deployment, provision the [HTTPS proxy](TECHNICAL_GUIDE.md) and a private absolute `YOUR_TURN_DATA_DIR`, `YOUR_TURN_PUBLIC_ORIGIN`, stable credentials, VAPID configuration, and a separate `QPRO_BACKUP_PASSPHRASE` of at least 20 characters. Provide `QPRO_BACKUP_DIR` on protected storage. Stop the old service before starting the new release. After the initial workspace upgrade, `python -m your_turn.release --start` runs checks, snapshots existing workspaces, applies migrations, performs maintenance and starts Waitress and its sender on loopback behind the proxy. Run this command under the operator's service manager. Never expose the review server.

Monitor `GET /health` for HTTP 200 with status `ok`. Hosted instances return HTTP 503 if the local database and identity directory are unavailable or mismatched, the worker heartbeat is at least two minutes old, or maintenance has been unsuccessful for 70 minutes. A failed maintenance run immediately clears the previous success. The worker updates its heartbeat every 20 seconds between delivery rounds. Local development and review servers can run without a sender and show `check worker` when idle. Health checks do not verify external push or payment delivery. Monitor process errors, storage usage and backup freshness separately. Log neither cookies nor authorization headers, private links, request bodies or secrets.

### Backup and restore

The sender checks hourly for cleanup and one encrypted backup per UTC date. The original loopback installation generates `instance/backup-passphrase.txt` on first use unless the environment supplies the key. Secure it separately from the archives. Hosted automatic backup requires the configured passphrase. Keep off-host copies and a retention policy for archives. No automatic archive deletion occurs. Snapshots use memory proportional to the combined data size.

```powershell
.\.venv\Scripts\python.exe -m flask --app your_turn backup instance/backups/manual.qpro
.\.venv\Scripts\python.exe -m flask --app your_turn restore instance/backups/manual.qpro instance/verified-restore
```

These commands use the default local installation. The destination must be new. Supply the original backup passphrase when restoring on another host. Back up externally provided signing and VAPID secrets separately. Restore checks the complete set of databases in a temporary folder before making the destination available. It verifies workspace identities, clears sessions, pending authenticator setups, unclaimed invitations, queued alerts and stale worker status, and generates new display credentials. Existing passwords, enabled authenticators and recovery codes reflect the snapshot date. Reconcile account changes since that date before allowing access. Review financial records and expired links before bringing a restored copy online. For rollback, stop writes and restore the corresponding application version and data together.

### Billing integration

QPro uses manually renewed plans denominated in whole INR. Production prices default to zero until configured. The preview prices are fictional. The operator can record a verified offline transaction with a unique reference. For online payments configure matching `QPRO_STRIPE_KEY` and `QPRO_STRIPE_WEBHOOK` secrets on a hosted HTTPS instance. Register `/stripe/events` for `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed` and `checkout.session.expired`. The signed payment event must match the invoice, currency and amount. A return visit alone never credits the invoice. Verify the complete flow in Stripe test mode before enabling real payments. See [Stripe Checkout fulfillment](https://docs.stripe.com/checkout/fulfillment) and [webhook signatures](https://docs.stripe.com/webhooks/signature).

The supplied service invoice is a basic receipt. Configure business identity, tax treatment, legal notices, refund policies and retention obligations with the operator before commercial rollout. The in-app privacy and terms page is a review draft. This review does not constitute a legal or independent security audit.
