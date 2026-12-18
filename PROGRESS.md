# QPro progress

## Ticket alerts and organization access · 18 December 2026

**Ready for deployment review.** The earlier Railway entry below describes the previous release.

- A notification tap returns to the matching ticket tab. With the tab closed, the visitor gets the timestamped notification text. Opening the app directly offers local QR scanning. The manual link entry form is gone.
- Waiting visitors who enable alerts can preview the foreground chime. The page shows a call banner. Web Push requests sound, vibration and high urgency, subject to phone and browser settings.
- The login heading is **Sign in**. All active organizations share the same features. Old access dates, staff quotas and branch quotas no longer apply. Roles, suspension, queue isolation and historical invoices remain in place. New service invoices are independent of access.
- Passed 59 selected backend tests, five additional partial checks, Chrome desk, visitor, QR, notification, language, accessibility and restart checks, and simulated Edge notification delivery. Password changes and numbering resets were excluded. The test queues were disposable.
- Pending after rollout — test an actual phone with the browser in the background. Record banner, sound, vibration, notification tap with the ticket open and closed, and any OS settings changed. Verify QR capture from the installed iOS app. Keep the existing hands-on printer and room listening checks open until confirmed.

## Railway workspace demo · 18 December 2026

**Live for fictional visits** at [QPro](https://qpro.up.railway.app/login). Production runs GitHub main commit [93fb2ba368f502c8d50f416eb63af549cc4b7175](https://github.com/ASHHH-07/QPro/commit/93fb2ba368f502c8d50f416eb63af549cc4b7175), deployment `d91d78b4-ae09-43de-9aa9-a7dc13df8f3c`. One Waitress instance runs the sender and maintenance worker. The GitHub deployment trigger remains paused pending owner approval. The documentation update does not change the deployed build.

| Check | Evidence |
| --- | --- |
| Passed · preflight | Clean fast-forward check, ancestry, dependency checks, 77 backend tests, Ruff, JavaScript syntax and 11 Chrome, accessibility and HTTPS suites. Python 3.13 Docker build excluded local data and survived a disposable volume restart. |
| Passed · isolated workflows | Parallel desks and backup under load, duplicate actions, tenant isolation, account recovery, report exports, 14 language packs and Arabic layout. Three additional disposable checks covered role changes and suspension, hours and plan limits, simulated settlement and signed asynchronous payment events. |
| Passed · cutover | Verified the old database locks independently after repeating the private export with file handles held open. Decrypted the backup offline, validated two SQLite files and both keys, then verified all original files byte for byte after deployment. Fresh path `/data/qpro-workspaces-v1`. No old accounts or visits imported. Removed the temporary SSH key from Railway and the operator PC. |
| Passed · access | Valid HTTPS, redirect, organization field, secure cookies, CSRF, private cache controls, role restrictions, stale desk and logout checks. Signed-out staff queue and board returned 401. Verified platform Super Admin and local admin and staff separately. The project Editor accepted the invite and confirmed access to Deployments. |
| Passed · live desk | Two default counters, empty queue and Ticket 1. Priority, two desks, private display and ticket agreement, recall, missed visit, return, cancellation, close and a single rating passed. Active and waiting visits blocked resets. Stale confirmation failed safely. Cancel, Escape, focus and reload passed in Chrome at 360 × 740. |
| Passed · restart | One controlled restart preserved the active call, session, ticket, display, signing identity and VAPID key. Readiness and worker health returned 200 with recent maintenance and heartbeat. Three fictional visits remained in closed history. Reset numbering left both counters on Normal, no active or waiting visits and next number 1. |
| Passed · recovery | Exported the UTC daily archive and a post-restart checkpoint off the volume. Restored both to separate unused directories. Verified database identities, roles, no pending invites or alerts, display rotation and queue state. The checkpoint retained three closed visits and cleared one session. No runtime code changes required. |

**Rollback** · Previous deployment `613dccac-a103-4616-badd-2629c68df57f` ran `9e4a1c39bcb7bd49ab70266582fa1fec5a826c38` at `/data`. Keep the trigger paused. Stop writes and alerts, save the new state, restore the matching old variables and path together and deploy the old SHA. Use one replica, `python -m your_turn.serve`, readiness `/healthz` and a 90-second timeout. Verify old sign-in and queue before reopening. See [recovery steps](TECHNICAL_GUIDE.md#production-recovery). The live service has not been rolled back.

**Open work**

- [ ] The second operator and listeners must record the [unaided walkthrough](DEMO.md), Android model, OS, browser, network, QR and background alert isolation, permission denial, opt-out, reconnect, paper fallback and English/Hindi speaker results. Check iPhone Home Screen delivery if available. Simulated alerts and automated audio tests do not prove device delivery or pronunciation.
- [ ] Confirm separate private transfers of the encrypted login and recovery packets. Change each initial password and generate one-use recovery codes privately.
- [ ] The Railway owner checks usage, archive freshness and availability on 19–21 December and after the Free transition. Trial reading on 18 December was approximately $4.99 remaining, disk 40/500 MB and memory 58/1024 MB. Sleep was off. Monitor [readiness](https://qpro.up.railway.app/healthz) and [worker health](https://qpro.up.railway.app/health) separately. Keep the ₹0 limit.
- [ ] Keep Stripe disabled. External checkout testing needs approved test credentials. Customer data and payments require owner-approved pricing, policies, privacy, retention and capacity review.

## Earlier work and review history

The entries below describe earlier revisions. The current desk updates automatically and offers only confirmed **Reset numbering** on an empty queue. The hosted display requires a private link. Sign-in uses the organization code, username and password.

## Workspace release on 18 December 2026

- [x] Owner approved merging the workspace branch and starting with a fresh hosted database. Fast-forward local main from `9e4a1c3` through `ffb595b` without conflicts. Preserve the feature branch.
- [x] Confirm the latest desk behavior. Staff with reset permission can restart numbering at 1 only after finishing all active and waiting tickets. Authenticator prompts were removed in the reviewed feature commit.
- [x] Add a Railway release test with a separate data folder, preserved demo database, first issue, encrypted backup, restore, restart and permission checks for all three roles.
- [x] Pass all 77 backend tests, all 11 Chrome and HTTPS rehearsal suites, dependency checks, Ruff checks and JavaScript syntax checks. Back up the fictional preview, restart it and verify its five sign-ins and sign-outs.
- [x] Verify Railway access, preserve the old data, deploy main with fresh credentials and verify the hosted worker and all three roles.
- [ ] Verify real device delivery, room audio and live payment configuration separately before onboarding customers.

## Main integration on 18 December 2026

The initial integration review used `feature/organization-workspaces` in the [isolated preview](REVIEW.md). The release above supersedes that review.

- [x] Integrate the eight main commits through `9e4a1c3` with the workspace branch at `493948f`. Resolve the 25 conflicting files. Preserve organization-owned staff access, private displays, ticket links, billing, reports and announcement playback.
- [x] Separate refresh, empty-queue numbering reset and confirmed end-of-day closure. Guard against concurrent calls, duplicate confirmations, stale desks and cross-organization changes. Confirm numbering restarts at 1.
- [x] Add [offline clinic conversion](CLINIC_UPGRADE.md). Rehearse with disposable databases created from the actual archived builds at `52694e1` and `9e4a1c3`. Confirm active links and numbering survive. Test enabled and disabled accounts, overlapping IDs, pending alerts, backup and restore, and refusal of incomplete or inconsistent data.
- [x] Pass all 76 backend tests, dependency checks, Ruff import and error checks, and JavaScript syntax checks. Pass all 11 browser and rehearsal suites covering QR decoding, counters, categories, both reset flows, simulated push, 14 languages, accessibility, workspaces, upgraded clinic links, product workflows and an HTTPS restart mid-call.
- [x] Back up the fictional review data and verify all five preview logins, access boundaries and sign-out. No operational database or live service was used for testing.
- [ ] Owner review and explicit approval before any main update or hosted change. Test the container build on a Docker host, verify the target volume and backups, rehearse the appropriate upgrade and rollback, then independently check real phones, room speakers and payment configuration before public use.

### Earlier Railway work recorded on main

The [demo](https://qpro.up.railway.app/login) was originally deployed from `e1781b4` and the GitHub connection verified at `52694e1`. Main recorded persistent queue and key checks on a single 500 MB volume, a synthetic subscription and a restart. A managed snapshot was unavailable during that rehearsal. Those results apply to the earlier release. The current branch was tested only on this computer. See [the hosting checklist](BUILD_PLAN.md#railway-free-deployment).

## Announcement review on 17 December 2026

- [x] Add a [local preview](http://127.0.0.1:5055/announcements) and a room display link. Visitors and staff can try a sample without making a queue request.
- [x] Generate six neural voice packs, including English and Hindi, and adjust pacing, volume, fades and the two-note cue across all 14 languages. Keep voice playback on the device.
- [x] Listen to English and Hindi samples, test all 14 clip indexes and verify playback, stop, language switching and accessibility in Chrome. The release suite passed all 61 tests.
- [ ] Confirm room speaker volume and pronunciation with local listeners before public use.

## Security and reliability review on 15 December 2026

The review branch is `feature/organization-workspaces`. See [the walkthrough](REVIEW.md) for local sign-in, review scenarios and deployment prerequisites.

- [x] Rotate session identifiers on branch switches and security updates. Bind authenticator setup to one session for ten minutes and require a fresh code for password changes when enabled.
- [x] Protect hosted room displays from first startup. Verify recall and reassignment after a display disconnects. Preserve the existing local single-organization display option.
- [x] Reject mismatched storage, stage complete restores, invalidate old display links after recovery and surface stale hosted workers. Test provider retries, incomplete events, incorrect amounts and duplicate delivery without real charges.
- [x] Verify migration and restore on private copies of four encrypted archives. Compare the original database before and after the upgrade. All eight tickets, eight calls, two counters, numbering, preferences and three accounts matched.
- [x] Upgrade setuptools and check 43 installed Python packages against the advisory service. The repeat scan reported no known vulnerabilities. Python lint, JavaScript syntax and dependency checks passed.
- [x] Run all nine browser suites, including accessibility, Hindi audio, mobile views, simulated push and the HTTPS restart. Verify the local app on port 5000 and the separate preview on port 5055. All eight sign-ins across both apps passed.
- [x] Pass all 59 backend tests, including 160 ticket lifecycles across four simultaneous organizations and an encrypted backup during service. The repeatable checks are in [test_reliability.py](tests/test_reliability.py).
- [ ] Owner review and merge. A public launch still needs hosted configuration, real payment and notification checks, independent security and legal review, and an operator rehearsal on the intended devices.

## Product review on 15 December 2026

- [x] Phase 5 — sign-in protection, recovery, sessions, permissions and backups.
- [x] Phase 6 — organization profiles, independent branches and schedules.
- [x] Phase 7 — operational reports and downloads.
- [x] Phase 8 — visitor check-in, waiting estimates, cancellations and recall.
- [x] Phase 9 — registration, plans, renewal, invoicing and support.
- [x] Phase 10 — release checks, single-host release automation and health monitoring implemented. See [the walkthrough](REVIEW.md).
- [x] All 48 backend tests passed, including recovery, tenant boundaries, issuing 40 tickets across eight threads, encrypted restore and signed payment replay. Chrome verified the mobile visitor journey, keyboard-accessible reports, organization controls and local HTTPS restart.
- [x] Verified both local backups in temporary restore directories. All eight tickets, eight calls, two counters, original accounts and numbering survived the upgrade. The original app runs on loopback port 5000. The isolated review app runs on 5055 with five tested logins.
- [ ] Owner review and merge. Public hosting, live provider onboarding, operator sign-off, external security and legal review, and real device checks remain outside the local release.

**Multi-organization review** — 15 December 2026. See [workspace setup and verification](WORKSPACES.md). The new branch runs locally and is awaiting review before merge.

**Phase 4 in progress** — 13 December 2026. The [temporary public demo](README.md#run-the-public-demo) passed the browser rehearsal and the physical Android notification retest. The remaining finish check is the [independent operator rehearsal](DEMO.md).

## Organization workspaces on 15 December 2026

- [x] Created `feature/organization-workspaces` and preserved the pending daily reset work separately.
- [x] Separate business administration, organization membership and queue access.
- [x] Protect room displays, private ticket links and notification delivery across organizations.
- [x] Verify migration, access controls, browser workflows and local review setup.
- [x] All 42 backend tests passed. Two test organizations issued Ticket 1 independently. Chrome verified setup, revocation, suspension, mobile layouts, accessibility, multilingual calls and simulated Web Push. The local HTTPS proxy and restart rehearsal passed.
- [x] A repeat HTTPS rehearsal exposed an early click before the desk connected. The desk now shows actions as unavailable until the first live update. Retested startup and restart, and confirmed the issue action becomes available on the running desk.
- [x] Verified the local backup against all eight tickets, eight calls, both counters, numbering and push tables. Checked all three roles on the loopback server. No test organizations or tickets were added to the local queue.
- [ ] Review and merge the branch. Before public use, verify hosting permissions, encrypted backup recovery, account recovery and production capacity. Physical phone alerts were not retested on this branch.

## Daily ticket numbering on 14 December 2026

- [x] Staff can see the next number and explicitly confirm a restart at Ticket 1. Cancel is focused first. The reset is manual and blocked while tickets are waiting or being served.
- [x] Preserve counters, categories, past tickets and private links. Reject stale confirmations when another desk issues a ticket or starts a new series. Announce a reused number even when the board missed the empty queue.
- [x] All 35 backend tests passed, including the upgrade of unused resets to Ticket 1. Chrome verified the reset with two desks, including cancellation, old links and spoken calls. The accessibility, queue, counter, category, simulated push and HTTPS restart checks passed.
- [x] Backed up the local queue and changed the pending first ticket from 0 to 1. Verified that all eight tickets and both counters, including their categories, matched the backup. The running staff desk showed 1 before and after cancellation. Confirmed resets used disposable queues.

## Local verification on 14 December 2026

- Repaired the moved Python environment, installed the project dependencies and upgraded the local database after verifying its backup. The local desk and display both connected in Chrome.
- Fixed a timing issue that blocked Escape immediately after a duplicate counter name error. The browser test now checks that the editor closes.
- All 30 backend tests passed. Chrome checked the live queue, category routing, counter management, accessibility and simulated Web Push. The local HTTPS rehearsal verified the server restart and session recovery.
- This run used local test queues. Physical phone delivery and the independent operator rehearsal were outside this check.

## QPro and international languages

QPro is the name on the desk, waiting-room board, ticket pages, printouts and Home Screen app. The Python package and server configuration names remain compatible with the earlier commands.

French, German, Spanish, Portuguese, Italian and Arabic bring the total to 14 languages. Each language supports browser detection, manual selection, room announcements and notifications. Arabic pages and notification text use right-to-left direction.

Chrome verified the QPro name and Home Screen manifest, the desk and private pages at 360 px, and playback of each language’s room prompts. Backend tests verified translated notification content and preservation of pending alerts during the database upgrade. The six additional translations and synthesized voices still need review by fluent speakers.

## Category queues and original language support

Existing counters and tickets start in Normal. Staff can assign Homeo or a custom category, share a category across counters and select a served category before issuing each ticket. Calls use arrival order within each category. The board tracks newly active calls even when ticket numbers arrive out of sequence.

The interface, notifications and recorded call prompts now cover English, Hindi, Malayalam, Tamil, Kannada, Telugu, Marathi and Bengali. Browser preferences determine the initial language. A manual choice is saved locally and **Automatic** restores detection.

Chrome checks covered mixed-category routing, manual and automatic language selection, the phone-width layout and playback of the six new voice packs. The push tests verified the translated payloads. Pronunciation and translations still need review by fluent speakers. The earlier Android tests did not cover all eight languages.

## Counter management

Staff can add, rename and delete counters. A blank name uses the lowest free number when adding a counter and restores the existing numbered label when editing. Names appear alongside numbers on the desk, board, personal page and Web Push notification. Audio announces the number.

- All 25 backend tests passed, including migration, simultaneous changes, access controls, stale actions, custom push destinations and preservation of past calls.
- Chrome verified changes across two desks, a custom name on the board and visitor page, Hindi audio for Counter 3, restoring a default name, deletion confirmation and the 360 px layout.
- The accessibility check covered the add and delete dialogs. The HTTPS rehearsal and notification simulation also passed.

## Phase 4 checklist

- [x] Launch a temporary public HTTPS instance through Cloudflare with a separate SQLite database on the demo PC.
- [x] Keep credentials, VAPID keys and the database outside source control. Run the sender with the hosted server.
- [x] Verify sign-in, protected staff writes, private links and a public board containing only ticket numbers and counters.
- [x] Exercise empty and busy counters, connection recovery, audio, print layout and denied notifications in Chrome.
- [x] Supply the [second-operator walkthrough](DEMO.md) and [deployment instructions](TECHNICAL_GUIDE.md#phase-4-deployment).
- [x] Confirm that the Android notification arrived during the public demo test.
- [x] Retest the Android alert after the initial sound and pop-up issue. The owner confirmed it worked as expected.
- [ ] Record the physical phone model, Android version and browser version.
- [ ] Have another person run the paper and phone sequence unaided and explain all three ways to follow a ticket.

## Phase 4 verification

| Check | Result |
| --- | --- |
| Physical Android | Passed on retest over public HTTPS. The first alert appeared only in the notification shade. The owner confirmed the alert worked as expected on the next test. The cause of the initial behavior is unknown. |
| Public HTTPS | Chrome on Windows signed in through the temporary Cloudflare URL, issued two fictional tickets and opened the first private page. The first ticket went to Counter 2 and the second to Counter 1. Both closed, the board cleared and staff signed out. No real push was sent in this browser run. |
| Public access | Signed-out queue reads and ticket creation returned 401. The public board returned only number and counter for each active call. The service worker loaded over HTTPS. |
| Local HTTPS and restart | Caddy and Waitress passed the browser rehearsal. The server restarted during Ticket 3 at Counter 2. The signed-in desk, public call and private page survived, and the operator closed the call. |
| Automated checks | All 30 backend tests passed, plus the Chrome workflow, category and counter management, HTTPS push simulation, accessibility checks and HTTPS restart rehearsal. |

The temporary address lasts only while the tunnel runs. The PC hosts the queue and must stay online. The stable-domain Caddy configuration was tested on loopback. No permanent domain or cloud server was provisioned.

## Phase 3 checklist

- [x] Serve a temporary HTTPS test site with a standalone manifest, icons and ticket service worker.
- [x] Add permission on tap, iPhone Home Screen instructions and ticket-specific opt-out.
- [x] Validate subscriptions and save each device’s language for that ticket.
- [x] Queue one alert per call and subscription in the call transaction. Deliver in a separate process.
- [x] Remove subscriptions and pending alerts on closure, opt-out and expiry.
- [x] Verify background delivery in Android Chrome on an emulator and rerun the earlier suites.
- [x] Verify the notification on a physical Android phone over USB.

## Phase 3 verification

| Check | Result |
| --- | --- |
| Physical Android | The owner confirmed the USB debugging test worked. See the [Phase 4 verification](#phase-4-verification) for the subsequent public HTTPS test. |
| Android background delivery | Android 15 emulator with Google Play and Chrome 124.0.6367.219, connected over forwarded loopback. Chrome registered a real subscription. With Settings in the foreground, FCM accepted the message with HTTP 201 and the notification panel showed “Ticket 1” and “Go to Counter 2”. |
| HTTPS in desktop Chrome | Passed with a temporary certificate. Simulated permission, browser subscription and push events exercised the live server, registration, installed-app link entry, reload, opt-out, language updates, permission denial and notification content. |
| Backend | All 17 tests passed. Coverage includes queue concurrency, subscription isolation, atomic rollback, deduplication, stale tabs, expiry, VAPID signing, encryption, invalid provider URLs and delivery failure. |
| Regression | Chrome live workflow, QR handoff, audio, keyboard, axe and virtual screen reader checks passed. |

See the [phone test procedure](TECHNICAL_GUIDE.md#phone-tests). iPhone Home Screen delivery and simultaneous isolation on two physical handsets remain unverified. Use the live ticket page on unverified devices.

## Phase 2 checklist

- [x] Poll the desk, board and private ticket while visible. Recover from disconnects and tab switches.
- [x] Support keyboard use, visible focus, readable calls and screen reader announcements.
- [x] Add opt-in room audio with one announcement per new call.
- [x] Generate a QR code for the private link without disclosing it to a third party.
- [x] Translate all pages and call messages into English and Hindi.
- [x] Verify the Phase 2 finish check and rerun the Phase 1 tests.

## Phase 2 verification

| Check | Result |
| --- | --- |
| Backend | Ten tests passed, covering the original lifecycle, persistence, concurrency, access controls, inline QR delivery and opt-in demo host. |
| Live workflow | Chrome updated a second desk, the display and two private tickets automatically. A disconnected visitor caught up after reconnecting. A simulated hidden tab refreshed on return. A failed server read preserved the last snapshot and recovered automatically. |
| Room audio | English and Hindi prompts played through Web Audio. Existing calls stayed silent on refresh and reload. Two simultaneous multi-digit test calls played in order without overlap. Muting left the calls visible. |
| Ticket handoff | A decoder read the rendered QR codes and matched each to its private URL. Chrome print styles hid the QR and URL. Clipboard success and denial were simulated. |
| Accessibility | Keyboard focus, language switching and the 360 px visitor layout passed. The virtual screen reader initially repeated each change three times. A single live-region update fixed the issue. The test now checks for one announcement per change. |

See the [test commands](TECHNICAL_GUIDE.md#verify-locally). Tests used temporary databases and headless Chrome on Windows. Physical phone scanning, printer output, room speakers and a native screen reader remain unverified.

## Phase 1 checklist

- [x] Read the brief, build plan and technical guide. Confirm the baseline and local toolchain.
- [x] Create the Flask package, SQLite schema, repeatable setup and local staff sign-in.
- [x] Implement ticket issue, FIFO calls, close and protected read endpoints.
- [x] Build the staff dashboard with printing and private link handoff.
- [x] Build the waiting-room board and individual ticket page.
- [x] Verify the [finish check](BUILD_PLAN.md#phase-1--build-the-ticket-lifecycle), simultaneous requests, persistence and access controls.
- [x] Document local setup and verify the browser workflow.

## Phase 1 verification record

| Check | Result |
| --- | --- |
| Ticket lifecycle in Chrome on Windows | Passed. Issued two fictional tickets. The board and first personal page showed Counter 2 after refresh. Ticket 2 stayed waiting. Closing Ticket 1 freed Counter 2 and cleared the call. |
| Restart and repeatable setup | Passed. A new server process reopened the same database after another `init-db`. Ticket 1 remained closed and Ticket 2 could be called at Counter 2. |
| Concurrent requests | Passed. Two counters received different tickets. Competing calls to one counter assigned just one ticket. Five simultaneous issues generated unique numbers. |
| Access controls and consistency | Passed. Tested authentication, CSRF, invalid and expired links, private responses, stale actions and rollback after a failed call insert. |
| Browser handoff | Passed at a 360 px visitor viewport. Chrome print styles hid the desk and private link. Clipboard success and denial were simulated. Physical printing was not tested. |

All eight [automated tests](tests/test_queue.py) and the [Chrome workflow](tests/browser_smoke.py) passed. See [verification commands](TECHNICAL_GUIDE.md#verify-locally). The demo uses local credentials and a 24-hour private link lifetime.

Use the [build plan](BUILD_PLAN.md) for the full acceptance criteria. Update this file with completed checks, blockers and the next milestone as work advances.
