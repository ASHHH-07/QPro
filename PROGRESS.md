# Your Turn progress

**Phase 2 complete** — 13 December 2026. The [local demo](README.md#run-phase-2-locally) supports live English and Hindi queue updates. Phase 3 is next and has not started.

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

## Later phases

- [ ] Phase 3 — optional ticket-specific Web Push, expiry and phone tests.
- [ ] Phase 4 — HTTPS deployment, persistent hosting and demo rehearsal.

Use the [build plan](BUILD_PLAN.md) for the full acceptance criteria. Update this file with completed checks, blockers and the next milestone as work advances.
