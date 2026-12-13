# Your Turn

Your Turn is a website that helps people take a number, wait comfortably, and find the right counter when called. The first version serves one clinic reception queue with two counters.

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
