# QPro progress

**Phase 4 in progress — 18 December 2026.** The [Railway demo](https://qpro.up.railway.app/staff) is live. Continue with the [phone and independent operator rehearsal](DEMO.md) and the [remaining hosting checks](BUILD_PLAN.md#railway-free-deployment). Audio and UI work follow the hosted tests.

## Clinic accounts — 18 December 2026

The owner can add clinics and manage individual staff logins. Staff in the same clinic share one queue. Other clinics have independent counters, categories, ticket numbers, resets, boards and private ticket links. The original queue keeps its existing URLs.

All 42 backend tests passed locally. Chrome verified owner setup at 360 px, a second clinic’s desk, ticket and board, and loss of access after disabling a staff login. The original browser rehearsal, simulated push and accessibility checks also passed. Real phone delivery on Railway still needs verification.

## Railway deployment — 18 December 2026

- **Release.** First deployed the runtime files from GitHub commit `e1781b4` by CLI. The service uses one instance, a 500 MB volume at `/data` and a new demo queue. Local tickets, passwords and keys stayed on the PC.
- **GitHub integration.** The repository owner installed the Railway app. Railway verified the connected account and successfully deployed `ASHHH-07/QPro` at `52694e1` on `main`. The existing service, domain and volume were reused. The readiness check, sign-in page and public board returned HTTP 200. The signed-out staff queue returned HTTP 401.
- **Verification.** All 38 backend tests passed locally. On Railway, Chrome verified staff sign-in and sign-out, two QR codes, 360 px ticket pages, Normal and Homeo routing, English audio playback, connection recovery, closing tickets and both reset choices. Signed-out queue reads returned 401.
- **Redeployment.** Ticket 1 stayed waiting and Ticket 2 stayed at Counter 2. The private links, counters, categories, VAPID public key and synthetic subscription survived. The synthetic subscription was removed before the call. No phone notification was sent in this test. The demo was left empty with both counters serving Normal, ready for Ticket 1.
- **Limits.** The workspace started on a no-cost 30-day trial with $5 credit. Real phone delivery still needs checking on the Railway domain. Railway declined the managed snapshot on this plan. The rehearsal used a temporary comparison of test state, not a restorable backup.

## Handoff — 18 December 2026

The [temporary public demo](README.md#temporary-pc-hosted-alternative) passed the browser rehearsal and physical Android notification retest on 13 December. Those results apply to the PC-hosted demo. Repeat the phone test on Railway with a fresh ticket and record the device details during the [independent operator rehearsal](DEMO.md).

The pre-deployment build passed 34 backend tests and six browser and deployment suites. The queue reset in `7f80c24` restarts numbering at 1 while preserving counters, categories and history.

## Reception desk fixes — 16 December 2026

- **First ticket after sign-in.** Staff controls start disabled while the desk loads. Once the first queue snapshot arrives and a category is selected, the first click opens one receipt.
- **Duplicate counter names.** Escape and **Cancel** close the editor as soon as the server rejects a save, even when the queue refresh is slow. The desk prevents another write during the refresh. It also keeps the editor open while a save is pending.
- **Regression checks.** The Chrome counter test reproduced both failures before the fixes. It now checks the initial button state, holds the refresh open after a duplicate name, verifies dismissal and keyboard focus, and issues Ticket 1. A separate repeat run passed five immediate issues across sign-in and reloads, plus four duplicate-name attempts using Escape and **Cancel**.
- **Data checks.** SQLite integrity and foreign key checks passed on the local and demo databases. The automated tests used disposable data.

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
- [x] Fix and verify ticket issuance on desk startup and dismissal after a rejected counter edit.
- [x] Publish the tested application changes and verify the Railway deployment, hosted workflow and restart persistence.
- [ ] Verify a real phone alert on the Railway origin, free-tier usage and wake-up after idle time.
- [ ] Record the physical phone model, Android version and browser version.
- [ ] Have another person run the paper and phone sequence unaided and explain all three ways to follow a ticket.

## Phase 4 verification

| Check | Result |
| --- | --- |
| Physical Android | Passed on retest over public HTTPS. The first alert appeared only in the notification shade. The owner confirmed the alert worked as expected on the next test. The cause of the initial behavior is unknown. |
| Android emulator, 16 December | Before the desk fixes, Android 15 with Chrome 124 received a real background alert for Ticket 1 at Counter 2 over forwarded loopback. Ticket 2 stayed waiting and closing Ticket 1 removed its subscription. The separate rerun after the fixes was inconclusive. Android repeatedly stopped responding before registration completed, even after a restart. Repeat the [phone check](DEMO.md#two-visitors-two-counters) during the operator rehearsal. |
| Public HTTPS | Chrome on Windows signed in through the temporary Cloudflare URL, issued two fictional tickets and opened the first private page. The first ticket went to Counter 2 and the second to Counter 1. Both closed, the board cleared and staff signed out. No real push was sent in this browser run. |
| Public access | Signed-out queue reads and ticket creation returned 401. The public board returned only number and counter for each active call. The service worker loaded over HTTPS. |
| Local HTTPS and restart | Caddy and Waitress passed the browser rehearsal. The server restarted during Ticket 3 at Counter 2. The signed-in desk, public call and private page survived, and the operator closed the call. |
| Automated checks, 16 December | After the desk fixes, all 30 backend tests and all six [browser and deployment suites](TECHNICAL_GUIDE.md#verify-locally) passed without external timing workarounds. These covered live updates, QR codes, audio, categories, 14 languages, counters, simulated push, accessibility and HTTPS restart recovery. The dependency check passed. |

The earlier Cloudflare address depended on the demo PC. The Railway service runs independently of that PC. The separate Caddy configuration was tested on loopback.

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
