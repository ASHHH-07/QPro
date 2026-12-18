# QPro demo rehearsal

Use fictional tickets. Keep the staff screen and private QR codes off the projector. Only the room display should be visible to the audience.

## Before the first visitor

1. Open the Railway [staff desk](https://qpro-production-1f13ca11.up.railway.app/staff) and [room display](https://qpro-production-1f13ca11.up.railway.app/board). Confirm the queue is empty. Leave existing calls alone on any shared queue. Staff **Refresh** opens a queue reset confirmation.
2. Open `/staff` on the laptop, sign in as `staff` with the demo password and check that Counters 1 and 2 are available. Assign both to Normal for the first run. Open `/board` on the room screen. Choose the audience’s language, select **Enable sound** and keep the board visible.
3. Disconnect USB from the Android phone. Use its browser camera or QR scanner and mobile data or Wi-Fi. Confirm the site has a trusted HTTPS address. Use a fresh ticket for each run.

## Two visitors, two counters

| Operator action | What to check |
| --- | --- |
| Issue the first ticket. Let the phone visitor scan the QR before pressing **Done**. | The number on the phone matches the number on the desk receipt. The page says **Waiting**. |
| Ask the visitor to choose a language and tap **Notify me when it's my turn**. Wait for confirmation and open another app. | The browser requests permission only after the visitor taps the button. |
| Issue the second ticket. Choose **Print ticket** and hand over the paper number. | The printout shows the number and directions. The private link and QR stay off the paper. |
| Call the next ticket at Counter 2. | The board shows and speaks the first number and Counter 2 once. The phone notification matches. The paper visitor is still waiting. |
| Keep Counter 2 busy. Mute the board. Call next at Counter 1. | Counter 2 offers **Close ticket**. The paper visitor can read the second number and Counter 1 even with the room muted. The first phone gets no second alert. |
| Close both tickets. Reopen the first private page. | Both counters are free, the board is empty, the phone says **Closed** and there is nobody left to call. |

If a notification fails, keep the live ticket and room display in view. Tell the audience which phone and browser you verified. Treat iPhone delivery as unverified until tested from the Home Screen.

## Category and language checks

1. Edit Counter 2 and select Homeo. Issue a Normal ticket first and a Homeo ticket second. Check that both have a **Next** marker and that the private pages show the right categories.
2. Call Counter 2 first. Only the Homeo ticket should change. Call Counter 1 next. The display should announce both numbers in call order, even though the second call has a lower ticket number. Close both tickets.
3. Choose another language on a ticket, reload, then select **Automatic**. Verify that the manual choice survives reload and automatic mode restores the preferred supported browser language. Confirm the room display keeps its own setting.
4. Try French, German or Spanish on the board and listen for the counter number. Select Arabic and check that the layout reads right to left. Switch back to the audience’s preferred language before the next call.

## Recovery checks

- **Empty queue** — Verify that **Call next** is unavailable.
- **Desk startup** — Reload the signed-in desk. With only Normal available, issue the first ticket as soon as the button becomes available. Check that one receipt opens and exactly one ticket joins the queue. Call and close it.
- **Duplicate counter name** — Give an idle counter a temporary name such as Pharmacy. Try adding another named pharmacy. As soon as the error appears, press Escape. The editor should close without adding a counter. Repeat with **Cancel**, then restore the original name.
- **Busy counter** — Check that the active number stays at its counter until staff close it. A second desk making a stale call should see a conflict and a refreshed queue.
- **Notifications off** — On a fresh ticket, decline permission or select **Turn off alerts**. Call the ticket. Check the live page and board, then close it.
- **Connection drop** — Open a new waiting ticket and disconnect only the phone from the network. Keep the last status visible with the interruption warning. Call the ticket from the desk, reconnect the phone and verify the correct counter appears. Close it.
- **Second operator** — Have another person run the two-ticket sequence unaided. Ask them to explain how to follow a paper ticket, how to follow the live page and what notification permission adds.

## Record the result

In [PROGRESS.md](PROGRESS.md), record the date, phone model, OS and browser versions, network, receipt of the correct alert and any missed checks. Keep passwords, QR codes, private links and subscription details out of the notes. Sign out after the run. Stop a temporary public tunnel only if using the PC-hosted alternative.
