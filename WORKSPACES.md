# QPro organization workspaces

For the separate seeded preview, account security, check-in, billing, reports and encrypted backups see the [product review](REVIEW.md).

## Review on one computer

Run the [local setup](README.md#run-locally), including `init-db`. Use [Sign in](http://127.0.0.1:5000/login) and the matching row. Credentials live in the server's private data directory. For the local app this is `instance`.

| Organization code | Username | Initial password file | Access |
|---|---|---|---|
| `platform` | `superadmin` | `super-admin-password.txt` | Organization names, codes, access status and platform events |
| `local` | `admin` | `local-admin-password.txt` | Original queue, team, staff invitations and room display link rotation |
| `local` | `staff` | `staff-password.txt` | Original reception desk and room display |

The original staff account still accepts a blank organization field. Keep password files out of chat, source control and screenshots. Use **Account** to change each initial password. Changing a password ends the account's sessions, including the current one. Password files and environment variables are used only when the directory is first initialized. They do not override later changes. Store current credentials in a private password manager.

### Give access to an organization

1. As the Super Admin, enter the organization's display name and a unique code such as `north-clinic`. Choose **Create organization**. Names appear on staff and visitor screens, so use a public-facing name. Codes are permanent and lowercase.
2. Confirm the recipient's identity. Give the intended administrator the activation address, organization code, username `admin` and single-use setup code privately. The code expires after 24 hours. Anyone who obtains it before redemption can claim the account. Replace a lost or exposed code under **Manage** before redemption.
3. In a separate browser profile, open the activation page. Enter the setup code and choose a password. Sign in with the new organization's code and username. The Super Admin cannot replace an invitation after activation, impersonate an administrator, manage their staff or use their desk through the platform console.
4. In **Team**, invite each staff member individually. Share their details privately. The administrator can disable staff, revoke a pending invitation, or replace a staff login with a fresh setup code. Each action revokes the old credentials and sessions. The team page also shows recent account changes.
5. Open **Room display** from the desk. Use that link on the room screen and enable sound. The link grants read-only access to current calls. To retire it, use **Team → Replace display link**. Reopen the new link from a refreshed desk. Hosted instances always require the private link. The legacy public `/board` and `/api/board` work only for the original local single-workspace setup until a second organization is created, the local link is replaced or local access is suspended.
6. Repeat with a second test organization in a different browser profile. Both desks should issue Ticket 1 independently. Call a ticket on only one desk, check its room display and private link, then close and reset it. The second queue must remain unchanged. For repeatable testing without adding any organizations to the real directory, run the automated walkthrough below.

Use separate browser profiles or devices for concurrent staff accounts. Tabs within one profile share a sign-in cookie. A loopback address is reachable only on the same computer. Give remote users the configured HTTPS origin after deployment.

### Manage the service

The **Organizations** screen shows onboarding and access status. Every active organization has the same features, with permissions set by role. **Business** handles applications, optional service invoices and support. Billing never changes workspace access. Suspending access requires typing the organization code. It invalidates sessions, unclaimed invitations and display links. The organization is omitted from alert processing. Resuming preserves the queue, but staff must sign in again and replace invalid invitations. Original private ticket links can work again until their normal expiry. An already delivered alert cannot be recalled.

## Access and data boundaries

- The directory database stores organization metadata, accounts, password hashes, invitation and session digests, login throttles and administrative events. Each dashboard shows its own 25 latest events. Staff sessions expire after 12 hours. The five-minute limits allow ten failed sign-ins per organization and username, 100 failed sign-ins or 100 recovery submissions per network address, and 120 self-service submissions per address and organization. The hosted server trusts the client address passed by one local proxy. Keep the Waitress listener on loopback and use the supplied Caddy configuration.
- The original operational database stays at `queue.sqlite3`. Additional queues use random IDs under `queue-workspaces/`. The app validates database identity before serving requests. Counter, category, ticket, call, numbering and push records stay within the selected queue. A staff request derives its organization from a server-validated session. User-entered names never become filesystem paths.
- Private ticket and room display credentials are URL fragments. The browser sends them in authorization headers. Each ticket grants access to just that ticket. The room display omits waiting lists and categories. Keep personal or medical information out of names, counters and categories. Anyone who receives a link can view its permitted content.
- Application access controls apply to web users. A trusted server operator with filesystem access can read SQLite files and credentials. Protect the host, backups, logs and data directory accordingly. These files are not encrypted by QPro. Use restricted filesystem permissions and encrypted storage. Keep the app behind HTTPS for network use. Avoid logging authorization headers, cookies and form bodies.

## Upgrade and backup

Stop the web process and sender before a planned backup. Make a private, consistent copy of the entire data directory, including the directory database, all operational databases, session secret and VAPID keys. Back up externally configured keys separately. Test recovery on a private copy. Restore the matching set together. Never substitute one organization's SQLite file for another. The server checks workspace identity and rejects mismatches.

For a local workspace upgrade, run `.\.venv\Scripts\python.exe -m flask --app your_turn init-db` for the default local directory and restart the web server and sender. Hosted startup runs these migrations against its configured directory. Existing staff must sign in again. Previous ticket numbers, counters, history and unexpired ticket links are retained. Keep any old single-queue server offline once multiple organizations are active.

For a new hosted installation, provide strong independent initial passwords with `YOUR_TURN_SUPER_ADMIN_PASSWORD`, `YOUR_TURN_LOCAL_ADMIN_PASSWORD` and `YOUR_TURN_STAFF_PASSWORD`. Set a unique `YOUR_TURN_SECRET_KEY`. Keep them out of Git. See [hosting instructions](TECHNICAL_GUIDE.md). QPro targets a single server with separate SQLite files. Before a public rollout, review hosting permissions, backup recovery, account recovery, traffic limits, retention needs and capacity with the operator. The original administrator can add other administrators. Users can generate a one-use recovery code in Account security. There is no email recovery or Super Admin reset of an activated administrator.

The original reception workflow retains 14 languages. The original management screens and new visitor actions have Hindi translations. Some newer administration pages and messages are English only.

## Verify without live data

Install the [test dependencies](tests/requirements.txt) in the virtual environment. The browser check uses local Chrome and temporary HTTPS, identities and databases. It also runs accessibility checks when the optional axe package is installed.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -q
.\.venv\Scripts\python.exe -m tests.browser_organizations
```

The tests cover organization provisioning, single-use invitations, duplicate ticket IDs, role restrictions, reset isolation, session revocation, display rotation, queue file mismatches and simulated notification delivery. No live customer or external notification provider is required.

### Storage checks on upgrade

Stop services and back up all databases together before the first upgrade. During migration QPro pairs the original local queue with its identity directory. Older installations without this marker must come from a known matching set. After migration a missing file or a pair from different installations prevents normal startup. Restore the matching set instead of initializing replacement files. Each additional workspace retains its own database identity. Keep database files and backups out of the web root.
