# Your Turn progress

**Phase 1 complete** — 13 December 2026. The [local demo](README.md#run-phase-1-locally) supports one reception queue, two counters and manual refresh. Phase 2 is next and has not started.

## Phase 1 checklist

- [x] Read the brief, build plan and technical guide. Confirm the baseline and local toolchain.
- [x] Create the Flask package, SQLite schema, repeatable setup and local staff sign-in.
- [x] Implement ticket issue, FIFO calls, close and protected read endpoints.
- [x] Build the staff dashboard with printing and private link handoff.
- [x] Build the waiting-room board and individual ticket page.
- [x] Verify the [finish check](BUILD_PLAN.md#phase-1--build-the-ticket-lifecycle), simultaneous requests, persistence and access controls.
- [x] Document local setup and verify the browser workflow.

## Verification record

| Check | Result |
| --- | --- |
| Ticket lifecycle in Chrome on Windows | Passed. Issued two fictional tickets. The board and first personal page showed Counter 2 after refresh. Ticket 2 stayed waiting. Closing Ticket 1 freed Counter 2 and cleared the call. |
| Restart and repeatable setup | Passed. A new server process reopened the same database after another `init-db`. Ticket 1 remained closed and Ticket 2 could be called at Counter 2. |
| Concurrent requests | Passed. Two counters received different tickets. Competing calls to one counter assigned just one ticket. Five simultaneous issues generated unique numbers. |
| Access controls and consistency | Passed. Tested authentication, CSRF, invalid and expired links, private responses, stale actions and rollback after a failed call insert. |
| Browser handoff | Passed at a 360 px visitor viewport. Chrome print styles hid the desk and private link. Clipboard success and denial were simulated. Physical printing was not tested. |

All eight [automated tests](tests/test_queue.py) and the [Chrome workflow](tests/browser_smoke.py) passed. See [verification commands](TECHNICAL_GUIDE.md#verify-locally). The demo uses local credentials and a 24-hour private link lifetime.

## Later phases

- [ ] Phase 2 — automatic updates, reconnect handling, accessibility and audio checks, QR codes and translation.
- [ ] Phase 3 — optional ticket-specific Web Push, expiry and phone tests.
- [ ] Phase 4 — HTTPS deployment, persistent hosting and demo rehearsal.

Use the [build plan](BUILD_PLAN.md) for the full acceptance criteria. Update this file with completed checks, blockers and the next milestone as work advances.
