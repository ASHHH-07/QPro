# Your Turn

Your Turn is a website that helps people take a number, wait comfortably, and find the right counter when called. The first version serves one clinic reception queue with two counters.

## Run Phase 1 locally

The [progress tracker](PROGRESS.md) records the current milestone and test results. Phase 1 supports sign-in, ticket issue, printing, private links, calling and closing. **Refresh the display and ticket pages manually.** The product overview below also describes planned features.

From the repository root in PowerShell, use Python 3.11 or newer.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app your_turn init-db
Get-Content .\instance\staff-password.txt
.\.venv\Scripts\python.exe -m flask --app your_turn run
```

1. Open the [staff desk](http://127.0.0.1:5000/staff) and sign in as `staff` with the generated password. Open [Room display](http://127.0.0.1:5000/board) in a second tab.
2. Select **Issue ticket**. Copy the private link into another tab before selecting **Done**. The link is shown only at issue time. **Print ticket** prints the public number and directions. Issue a second fictional ticket the same way.
3. Select **Call next** at Counter 2. Refresh the display and both personal pages. The first visitor should see **Go to Counter 2** and the second **Waiting**.
4. Select **Close ticket** at Counter 2. Refresh to see the first ticket marked **Closed** and the call removed. Stop the server with Ctrl+C and repeat the last command to resume the same queue.

The local demo uses JavaScript and a loopback address. Open private links on the same computer. Keep the ignored `instance/` folder private. It holds the SQLite database, generated password and session key. See the [technical guide](TECHNICAL_GUIDE.md#local-setup) for configuration and tests.

## The problem

A spoken queue call can leave out a Deaf or hard-of-hearing visitor. A display on its own can leave out a blind visitor. Someone who speaks a different language may miss the counter directions, and a person who finds it difficult to stand may stay near the desk to avoid missing their turn. A visitor should be able to get the same ticket call in a format they can use.

## What we're building

| Page | What it does |
| --- | --- |
| **Staff dashboard** | Staff sign in, issue a numbered ticket, select a counter, call the next person, and close the ticket when the interaction ends. |
| **Waiting-room display** | Shows active calls in large text and speaks new calls after staff enable sound. Visitors can use this page with a paper ticket and an existing room screen and speaker. |
| **Personal ticket page** | Shows one visitor's ticket status and counter. The visitor opens a private link or scans its QR code. They can choose their language and optionally enable a phone notification. |

Staff issue **Ticket 24** and give the visitor the number. When Counter 2 is ready, staff click **Call next**. The waiting-room display shows and says “Ticket 24, go to Counter 2.” The personal page updates. If the visitor enabled Web Push, their phone can show the same message while they're using another app. [MDN Web Push guide](https://developer.mozilla.org/en-US/docs/Web/API/Push_API)

The scope is a first-come, first-served reception queue with an English interface and one locally relevant language. The website uses ticket numbers and keeps the visitor's name, phone number, and medical details outside the workflow. The alert channel is Web Push. On an iPhone, the optional phone alerts require adding the website to the Home Screen first. [Apple WebKit guide](https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/)

## How to use these files

1. Follow the [phase-by-phase build plan](BUILD_PLAN.md) in order. Each phase has a finish check.
2. Use the [technical instructions](TECHNICAL_GUIDE.md) for the stack, page and API routes, data model, and local setup.

The hackathon demo is complete when a visitor following the room display and a visitor following their phone can both identify the correct ticket and counter. Use fictional tickets and test a real phone push before including it in the live demo.
