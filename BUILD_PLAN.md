# QPro build plan

Work through the phases in order. Keep a runnable demo at the end of each phase. Use fictional tickets throughout development and testing.

Phases 1–3 are complete. **Start here next time.** Deploy QPro on Railway Free, test the hosted app and finish Phase 4. Audio improvements come next, followed by the UI redesign. The [progress record](PROGRESS.md) distinguishes local results from hosted tests.

## Railway Free deployment

**Agreed 18 December 2026.** The budget is ₹0. The temporary PC-hosted demo has been tested. Railway deployment and verification are pending. Allow roughly 2–4 hours for setup and initial testing once account access is available, plus a few days of observation.

### 1. Deploy the tested version

- [ ] Check `git status` in the original QPro workspace before deploying. At handoff, the desk startup fixes, counter editor fixes and confirmed queue reset are local changes beyond application commit `c5004b8`. Review, test, commit and push the intended release. Verify that GitHub contains those changes before connecting Railway.
- [ ] Confirm access to Railway and the GitHub repository. Check the [Free plan](https://docs.railway.com/pricing/free-plan) and whether the account is on a trial. Keep the deployment free. If a paid upgrade is needed, stop and discuss options.
- [ ] Adapt [the hosted launcher](your_turn/serve.py) for Railway's assigned port and proxy. Preserve the local setup, HTTPS origin checks and staff protections. Run one Waitress instance with its built-in alert sender.
- [ ] Connect the GitHub release to one Railway service. Attach a [persistent volume](https://docs.railway.com/volumes) at `/data` and set `YOUR_TURN_DATA_DIR=/data`. Keep SQLite and stable VAPID keys on persistent storage. Configure staff credentials, session secret and push contact privately. Keep local databases, credentials and private keys out of Git.
- [ ] Generate a [Railway HTTPS domain](https://docs.railway.com/networking/public-networking) and set `YOUR_TURN_PUBLIC_ORIGIN` to that exact origin without a trailing slash. Verify `/api/board` responds and signed-out staff requests are rejected.

### 2. Test Railway and finish Phase 4

- [ ] Test the hosted desk, room display and private QR page with fictional tickets. Check category routing, spoken calls, live updates, close and reconnect. Verify that cancelling a reset leaves tickets alone and confirming starts at Ticket 1 while keeping counters and categories.
- [ ] Back up the demo data and redeploy with a test ticket active. Confirm the queue, counters, categories, private link and alert subscription survive. Test wake-up after idle time on the Free plan and monitor usage for a few days.
- [ ] Follow the [two-visitor rehearsal](DEMO.md) with a second operator. Use a fresh QR code on the Railway domain and opt in again. Confirm a real Android background notification with the right number and counter, no alert for the other ticket, and a working paper and live-page fallback.
- [ ] Record the deployed commit, public URL, test date, phone model, OS, browser version, network, results and remaining issues in [PROGRESS.md](PROGRESS.md). Finish Phase 4 when the hosted checks pass and the operator can run the demo unaided and explain all three ways to follow a ticket.

### 3. Improve audio, then UI

After the hosted tests, use rehearsal feedback to prioritize **Phase 5 audio**. Start with voice clarity, pronunciation, pacing and natural number reading. Check the announcements on room speakers with fluent listeners.

Then begin **Phase 6 UI**. Review the staff desk, room display and mobile ticket page. Preserve keyboard and screen reader support, translations, right-to-left layout and phone usability. Test each change locally before updating the hosted demo.

## Phase 1 — build the ticket lifecycle

1. Set up Flask, SQLite, and the three page routes described in the [technical guide](TECHNICAL_GUIDE.md). Add a development staff account and seed Counter 1 and Counter 2.
2. On the staff page, add **Issue ticket**, **Call next**, and **Close ticket**. Show the waiting list and which ticket is active at each counter. Generate a public ticket number and a private ticket link when issuing a ticket. Show the number in a printable view and make the link easy to copy.
3. Build the read-only waiting-room and personal ticket pages. Start with data loaded when the pages open and use manual refresh to verify that they show the same call.

**Finish check.** Issue two tickets, call the first at Counter 2, and refresh the other pages. The board and first ticket show Counter 2, and the second ticket still says **Waiting**. Closing the first ticket frees the counter. Restart the server and confirm the remaining state is still there. Test simultaneous calls from both counters and confirm each gets a different ticket when two are waiting.

## Phase 2 — make the queue live and accessible

1. Refresh queue and ticket data automatically while each page is visible. Refresh immediately when the visitor switches back to their ticket. Show a clear message when updates are interrupted and refresh from the server on reconnect.
2. Add large ticket and counter text, keyboard controls, visible focus, and status updates that a screen reader can announce. Keep the room board text visible after the spoken call.
3. Add an **Enable sound** button to the room display, then speak each new call once. Add a QR code for private ticket links alongside the copyable link. Translate fixed labels and call messages into English and one language selected for the demo audience.

**Finish check.** Use three tabs to issue, call, and close tickets with automatic updates. Turn down the audio and follow the room display by sight. Then follow a personal ticket with a keyboard and screen reader. Verify both languages, confirm audio doesn't repeat just because the room screen refreshes, and disconnect and reconnect a ticket page to confirm it catches up.

## Phase 3 — add optional phone notifications

1. Serve an HTTPS test site. Add the web app manifest, service worker, and **Notify me when it's my turn** button. Save the subscription for that ticket only. Add instructions for iPhone visitors to add the website to their Home Screen.
2. When staff call a ticket, queue one Web Push alert for its opted-in device. Display the ticket number and counter in the phone notification. Keep the queue moving even if push delivery fails.
3. Let visitors turn alerts off. Expire the notification subscription from the ticket when it is closed or reaches its expiry. Keep the room display and live ticket page available throughout. [MDN Push API](https://developer.mozilla.org/en-US/docs/Web/API/Push_API) · [Apple WebKit guide](https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/)

**Finish check.** On a supported Android phone, enable alerts, switch to another app, then call the ticket from a second device. Check the notification panel for the correct ticket and counter. Repeat on an iPhone from the Home Screen version if a device is available. Deny permission on a separate test ticket and confirm the board and ticket page still work. Verify that a different ticket's device receives nothing.

## Phase 4 — deploy and rehearse the demo

Use the [Railway checklist](#railway-free-deployment) above for the hosted demo. The [technical guide](TECHNICAL_GUIDE.md#phase-4-deployment) covers the existing PC and Caddy setups. Give the [rehearsal instructions](DEMO.md) to the second operator.

1. Deploy one HTTPS instance with persistent storage. Keep staff credentials and push keys in server configuration. Check that staff actions require sign-in and the public board exposes only ticket numbers and counters.
2. Rehearse with a staff laptop, a room display or projected tab, and a phone. Load two tickets and leave the phone on another app before calling its ticket. Also show a visitor following the same queue using a paper number and the room display.
3. Rehearse an empty queue, a busy counter, a connection drop, and a phone with notifications off. Record which phones and browsers you tested. If a phone cannot be verified, demonstrate its live ticket page and label push support for that device as unverified.

**Finish check.** A second person can run the demo from ticket issue to close. They can also explain what a patient sees with a paper ticket, with the live page, and with optional push enabled.
