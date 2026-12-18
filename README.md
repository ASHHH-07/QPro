# QPro

QPro helps people take a number and find the right counter when called. Each service category has its own waiting list. A new desk starts with Counter 1 and Counter 2 in **Normal**.

This branch is for [local review](REVIEW.md). The [Railway demo](https://qpro.up.railway.app/login) runs separately from `main`. See [progress](PROGRESS.md) for test results and outstanding device checks. Before releasing over an existing clinic installation, follow the [offline migration guide](CLINIC_UPGRADE.md).

## Review the finished branch

Run `.\.venv\Scripts\python.exe -m your_turn.review` after installing the requirements. Open [the isolated preview](http://127.0.0.1:5055/login) and use the private sign-ins in `instance/review/logins.txt`. The preview includes two fictional queues and 14 days of history. See the [review walkthrough and release instructions](REVIEW.md).

## Manage organizations

See the [organization setup and review guide](WORKSPACES.md) for sign-in details, staff invitations, access controls and backup instructions. The Super Admin manages registrations, organizations, subscription plans, billing and business support. Each organization has an independent desk, team, display link and ticket sequence. The original desk uses the organization code `local`. Imported clinics keep their individual codes.

Open **Room display** from the signed-in desk. Hosted servers require the private link from the start. The old public board in local mode stops working when a second organization is added. For a walkthrough with disposable organizations, run `.\.venv\Scripts\python.exe -m tests.browser_organizations` after installing the test dependencies.

## Run the public demo

The temporary Cloudflare demo uses its own queue, password and notification sender. From PowerShell in the project folder, check the current address and password privately.

```powershell
Get-Content .\instance\demo\url.txt
Get-Content .\instance\demo\staff-password.txt
```

If the demo is stopped, follow the [launch instructions](TECHNICAL_GUIDE.md#temporary-cloudflare-demo). Each launch creates a new address. Keep this computer awake and online.

1. Open the address with `/staff` appended and sign in as `staff`. Use **Room display** from the desk on the room screen and enable sound.
2. Disconnect the phone from USB. Issue a new ticket, scan its QR code and allow notifications. Switch to another app and call the ticket at Counter 2. Check the ticket number and counter on the phone and board.
3. Follow the [two-visitor rehearsal](DEMO.md) with a second operator. When finished, close the tickets, sign out and stop the public link.

```powershell
.\.venv\Scripts\python.exe -m your_turn.demo --stop
```

## Start a new day

On the staff desk, finish all waiting and active tickets. Under **Waiting list**, select **Reset numbering**. Check the confirmation and choose **Yes, reset**. **Next ticket** changes to **1**. The next visitor receives Ticket 1, then 2, 3 and so on across all categories.

If visits remain unfinished and the day must end, choose **Reset queue**. Confirm only after checking the waiting list and open calls. This closes all outstanding tickets in the current workspace and clears queued alerts. Another desk changing the queue invalidates your confirmation. **Refresh** only reads the latest queue.

Both resets require reset permission. Cancel or press Escape to leave the queue alone. Both preserve counters, categories, accounts, history and original ticket expiry times. Automatic daily numbering is optional in **Workspace** and waits for an empty queue.

## Route tickets by category

1. On the staff desk, use the pencil on an idle counter or choose **Add counter**. Set **Category** to **Normal**, **Homeo**, an existing category or **+ New category**. Save the change.
2. Choose a category beside **Issue ticket**. Only categories served by current counters appear here. A single category is selected automatically. With multiple categories, choose one for each visitor.
3. Each **Call next** button takes priority tickets first, then the oldest ordinary ticket in that counter’s category. Two counters assigned to Homeo share the same Homeo queue. The waiting list marks the next ticket in each category.

For example, if Ticket 1 is Normal and Ticket 2 is Homeo, the Homeo counter calls Ticket 2. Ticket 1 remains first for Normal. Ticket numbers are unique across the desk between resets. The last counter serving a category cannot be removed or reassigned while anyone is waiting for it.

## Choose a language

The desk, room display and ticket page each start in the first supported language in the browser’s preferences, falling back to English. Choose a language from the globe menu to override it. **Automatic** restores browser detection. The desk and sign-in page share a preference. The display and ticket pages remember their own choices.

QPro supports 14 languages for the interface, spoken calls and phone notifications. Choose English, Hindi, Malayalam, Tamil, Kannada, Telugu, Marathi, Bengali, French, German, Spanish, Portuguese, Italian or Arabic. Arabic uses a right-to-left layout. Staff-entered names stay as typed. The public board and notifications omit the category.

## Manage counters

On the signed-in desk, look under **Service counters**.

- Choose **Add counter**. Leave the name blank for the next available number, or enter a public name such as **Pharmacy**.
- Select the pencil to edit a name. Clear it and save to restore the numbered label.
- Select the trash icon and confirm to remove an idle counter. At least one counter must remain. Close a busy counter’s ticket before editing or deleting it.

Other desks update automatically. The board, ticket page and notification show custom names with their numbers. Room audio announces the number, so keep that number visible at the physical counter. Never put visitor information in counter names.

## Run locally

Use [Announcement preview](http://127.0.0.1:5000/announcements) on the local server or follow **Announcement preview** from the room display. Choose a language, enter a sample ticket and counter, and select **Play sample**. This plays on the current device and leaves the queue untouched. Use headphones if visitors are nearby.

The desk, room display and private ticket pages update automatically while visible. A visitor can opt in to a single Web Push notification for their ticket.

From the repository root in PowerShell, use Python 3.11 or newer.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app your_turn init-db
Get-Content .\instance\staff-password.txt
.\.venv\Scripts\python.exe -m flask --app your_turn run
```

For notifications, keep a second PowerShell window running in the same folder. The queue and live pages work independently of this sender.

```powershell
.\.venv\Scripts\python.exe -m flask --app your_turn send-alerts
```

1. Open the [staff desk](http://127.0.0.1:5000/staff) and sign in as `staff` with the generated password. Use **Room display** to open a separate visible window. Choose the room language and select **Enable sound**.
2. Select **Issue ticket**. Copy the private link into a new tab before selecting **Done**. The link and QR code appear only at issue time. **Print ticket** prints the public number and directions. Issue a second fictional ticket the same way.
3. On the first waiting ticket, select **Notify me when it's my turn** and allow notifications. Switch to another app once the page confirms alerts are on. **Turn off alerts** cancels just this ticket on this device.
4. Select **Call next** at Counter 2. The room display should show and announce the first ticket. Check the notification for the ticket number and **Go to Counter 2**. The second ticket stays **Waiting**. Switch back to a hidden page to fetch the latest status immediately.
5. Select **Mute sound** to follow calls visually. Select **Close ticket** at Counter 2. The call disappears from the board and the personal page shows **Closed**. Stop both processes with Ctrl+C and restart them to resume the same queue.

The default loopback link works only on the demo computer. See the [phone instructions](TECHNICAL_GUIDE.md#phone-tests) for USB forwarding or private LAN testing. On iPhone, copy the link and use Safari’s **Share → Add to Home Screen**. Open QPro and paste the link. Keep the ignored `instance/` folder private. It holds the organization directory, queue databases, initial passwords, session key and VAPID private key. See the [technical guide](TECHNICAL_GUIDE.md#verify-locally) for tests.

## The problem

A spoken queue call can leave out a Deaf or hard-of-hearing visitor. A display on its own can leave out a blind visitor. Someone who speaks a different language may miss the counter directions, and a person who finds it difficult to stand may stay near the desk to avoid missing their turn. A visitor should be able to get the same ticket call in a format they can use.

## What we're building

| Page | What it does |
| --- | --- |
| **Staff dashboard** | Staff sign in, issue a numbered ticket, select a counter, call the next person, and close the ticket when the interaction ends. |
| **Waiting-room display** | Shows active calls in large text and speaks new calls after staff enable sound. Visitors can use this page with a paper ticket and an existing room screen and speaker. |
| **Personal ticket page** | Shows one visitor's ticket status and counter. The visitor opens a private link or scans its QR code. They can choose their language and optionally enable a phone notification. |

Staff issue **Ticket 24** and give the visitor the number. When Counter 2 is ready, staff click **Call next**. The waiting-room display shows and says “Ticket 24, go to Counter 2.” The personal page updates. If the visitor enabled Web Push, their phone can show the same message while they're using another app. [MDN Web Push guide](https://developer.mozilla.org/en-US/docs/Web/API/Push_API)

The website uses ticket numbers and keeps the visitor's name, phone number and medical details outside the workflow. Use general service labels for categories. The alert channel is Web Push. On an iPhone, the optional phone alerts require adding the website to the Home Screen first. [Apple WebKit guide](https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/)

## How to use these files

1. Follow the [phase-by-phase build plan](BUILD_PLAN.md) in order. Each phase has a finish check.
2. Use the [technical instructions](TECHNICAL_GUIDE.md) for the stack, page and API routes, data model, and local setup.

The hackathon demo is complete when a visitor following the room display and a visitor following their phone can both identify the correct ticket and counter. Use fictional tickets and test a real phone push before including it in the live demo.
