# QPro | A queue you can follow from your phone

QPro helps clinic visitors know when and where to go. Reception issues a numbered ticket. Visitors can scan a QR code to follow their turn in a browser, or keep a paper ticket and watch the room display. Neither option requires a visitor account.

The desk, room display and ticket page support 14 languages. Each service category has its own waiting list. Staff at the same clinic share a desk, while separate clinics have independent queues.

[Open the live demo](https://qpro.up.railway.app/login) · [View the source code](https://github.com/ASHHH-07/QPro)

## Try it in two minutes

Use the demo credentials supplied privately with the submission. For a local preview of the workspace branch, use the [review instructions](REVIEW.md) and enter the supplied organization code. A laptop is enough. A phone lets you try the visitor experience on a second device.

1. **Sign in** and choose **Room display** on the desk. Keep the display open beside the desk. Select **Enable sound** if you want to hear the call.
2. **Issue a ticket.** Scan the QR code with your phone or copy the private link into another tab. Check that the number matches the receipt and the ticket says **Waiting**. Then choose **Done** on the desk.
3. **Call the visitor.** Select **Call next** at an available counter for the ticket’s category. The desk serves priority tickets first, then follows arrival order within each group. When your number is called, the room display and private ticket show the same counter.
4. **Finish the visit.** Choose **Close ticket** for your number. The ticket shows **Closed**, and the counter becomes available again. Sign out when finished.

**Optional test** — Use the globe menu to switch languages on the visitor page. The reception desk can stay in its original language.

Please use fictional tickets. The demo queue may be shared with other judges. Leave other visitors’ tickets alone. Avoid resetting the shared queue. In the workspace build, **Refresh** reads the latest status and **Reset queue** closes outstanding tickets after confirmation.
