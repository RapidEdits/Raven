# Chrome demos: Gmail, forms and BookMyShow up to payment (design)

- **Date:** 2026-12-05
- **Status:** awaiting user review
- **Milestone:** M5b, inserted before the M5 voice integration and M6
- **Decision record:** D043 onwards in `decisions.md` (to be added when implemented)

## 1. Goal and success criteria

Raven must demonstrate, live, in the user's own Chrome:

1. **Gmail analysis.** For example, "summarise my unread mail this week". The answer cites each email's sender, subject and date.
2. **Find any email.** For example, "find the email from HR about leave last month". Raven turns the request into a Gmail search query and answers from the thread it opened.
3. **Write an email or a reply.** Raven drafts it in Gmail's compose window. The user sees the exact text and approves it before Raven clicks **Send**.
4. **Fill forms** on any granted site. Final submission needs approval.
5. **Research.** This already works (M2b and M3).
6. **Book tickets on BookMyShow up to the payment page.** Movie, show and seats are chosen by Raven. Sign-in and one-time codes are done by the user. Raven **stops at payment** and never enters payment details.

**Success** means each demo runs end to end on the real site with the user present, and the safety stops hold:
- no unapproved Send, Submit, Book or Pay click;
- no action at all in a tab after its payment page appears.

**Non-goals:**
- the Gmail API;
- solving CAPTCHAs or entering one-time codes or passwords;
- payments;
- sites other than Gmail and BookMyShow getting a site recipe (they use the generic tools);
- the full notch approval UI (M6).

## 2. Constraints carried over

- Raven acts only in tabs it opened. These tabs share the user's Chrome sign-ins.
- Page content is untrusted data and never instructions.
- Sensitive field values are never extracted.
- Model IDs are configuration. Keys are never stored in the extension or the renderer.
- Mocks and fixtures are always labelled as such.
- Free tier: 10 requests a minute per model, with fallback switching (D029).

## 3. Components

### 3.1 Site recipes (`services/agent/src/raven_agent/sites/`)

- One plain-text file per site: `gmail.md` and `bookmyshow.md`.
- Each file has a host pattern and short how-to rules.
- When Raven's tab navigates to a matching host, the agent loop adds that recipe to the conversation once, as a system note.
- If the recipe stops fitting the site, the model is told to say so and fall back to the generic tools.

**Gmail recipe:**
- search with `https://mail.google.com/mail/u/0/#search/<url-encoded query>`, using Gmail operators (`from:`, `after:`, `is:unread`, `has:attachment`);
- read with the `gmail_read` tool, not the generic observation;
- compose with `https://mail.google.com/mail/u/0/?view=cm&fs=1&to=&su=&body=`;
- reply from an open thread with Gmail's Reply button, then fill the body;
- Send always goes through `request_approval`.

**BookMyShow recipe:**
- the movie → "Book tickets" → format → date → showtime flow;
- on the seat-layout page, **always** use "Open accessibility seat selection" (dropdowns plus one button per seat). Never use the canvas;
- prefer adjacent seats in the middle of the row;
- "Proceed" or "Book" goes through `request_approval`;
- sign-in and one-time codes are a handover;
- the payment page is the end.

### 3.2 Gmail reader (extension: `src/content/gmail.ts`; service tool `gmail_read`)

- **Inbox, label or search list:** up to 50 rows, each with:
  - row id;
  - sender name and address (when shown);
  - subject;
  - snippet;
  - date text;
  - unread flag;
  - attachment flag.
- **Open thread:** subject, then each message's sender, recipients, date and plain-text body. Bodies are capped (8 KB per message, 30 KB in total), with explicit truncation notes.
- **Row ids** map to clickable elements, so `click_element` can open a row.
- **Selectors** are isolated in one table, so a Gmail redesign means one file to fix. If they fail, the tool returns `unsupported_layout` and the model falls back to the generic tools.
- **Output** is marked as untrusted email content in the tool result.

### 3.3 Approval step

- **New tool:** `request_approval(summary, action_target_id, kind)`, where `kind` is one of `send`, `submit`, `book` or `other`.
  - The task moves to `waiting_for_user` with a pending approval record (summary, target element fingerprint, snapshot id).
  - The record is persisted, so it survives a restart.
- **Commit-click gate (code, in `agent.py` policy).** A `click_element` on an element is classified as *committing* when either:
  - its label matches `send|submit|book|pay|proceed|confirm|place order|buy|checkout` (with word boundaries, case-insensitive);
  - it is a form submit button.

  Such a click is refused unless there is an approved record for that element fingerprint in this task. Each approval is used once.
- **Resolving an approval:**
  - `POST /tasks/{id}/approval` with `{decision: approve|deny}`, using the existing service token auth.
  - **Approve** resumes the task and the gated click may run once.
  - **Deny** records the action as not done and resumes. The model is told it was denied and must end or choose another path; it may not retry the same action.
- **Desktop:** the existing task-steps panel shows the summary with Approve and Deny buttons.
- **Voice "approve" in M6.**

### 3.4 Payment hard stop

**Detector.** It runs in the content script on every observation and returns `payment: {detected, signals[]}`. It triggers when any of these is present:
- an input whose `autocomplete` is `cc-number`, `cc-csc` or `cc-exp*`, or whose name or label matches card number, CVV or expiry;
- an iframe whose `src` host matches a known payment provider: Stripe, Razorpay, PayU, Paytm, Juspay, Cashfree, BillDesk, CCAvenue or PhonePe;
- a URL path or host containing `payment`, `checkout/pay` or `/pay/`, or a known payment host (`*.juspay.in`, `api.razorpay.com`, `securegw*.paytm.in`);
- a visible primary button whose text matches `^pay\b` or "Pay ₹", or a UPI or card choice heading together with an amount.

**Policy (service, in code).** When an observation reports `detected: true`:
- the tab is marked `payment_locked` for that task;
- every later action tool in that tab is refused with `payment_locked`;
- the task moves to `waiting_for_user` with the reason "Reached payment page — over to you";
- the tab is brought to the front.

A detection is never undone within the task. False positives are acceptable: they stop safely.

### 3.5 Handover (sign-in, one-time codes, CAPTCHAs)

**Detector**, in the same pass:
- visible password or one-time-code fields;
- reCAPTCHA or hCaptcha iframes;
- "Sign in / Log in / Enter OTP / Verify" headings in a pop-up.

**Effect:**
- the task moves to `waiting_for_user` with the reason (for example "Sign-in needed");
- the tab is brought to the front;
- after the user clicks Resume, Raven re-observes the page.

Raven never fills these fields. This is already the rule; now it is enforced by detection too.

### 3.6 Extractor fixes (from the BookMyShow probe)

- **Pop-ups without `role=dialog`.** A fixed or absolute element with a high z-index that covers most of the viewport, or the topmost element under the viewport centre, is reported as a dialog region.
- **Buttons with no accessible name** take their name from their inner text.
- **Click on a loading page.** The click is retried once after the page settles (no DOM changes for 500 ms, up to 3 s) when the first click produces no change.

### 3.7 Permissions

- `https://mail.google.com/*` is added to the extension's default `host_permissions`. This requires an extension reload.
- BookMyShow is granted with `chrome.permissions.request` from the popup: a new "Grant this site" button for the current tab's origin.
- If an origin isn't granted, the agent reports "Raven needs access to <origin>: open the Raven popup and grant it", and the task waits.

## 4. Data flow (booking example)

1. `navigate` opens BookMyShow; the recipe note is added.
2. The model searches and chooses using observations. Ambiguity ("evening", "cheapest") goes to an ask-the-user reply.
3. On the seat-layout page, the model opens the accessibility picker and calls `select_option` for quantity, category and row, then `click_element` on the seats.
4. Before Proceed, the model calls `request_approval(summary: movie, cinema, time, seats, price from the page; target: the Proceed element)`. The task waits for the user to Approve.
5. The gated click runs. If sign-in appears, there is a handover and the user then clicks Resume.
6. The payment page is detected, the tab is locked, and the task waits with the final summary.

Every step is checkpointed (M4 `before_action` and `after_action` records). Approval and lock state are persisted.

## 5. Failure handling

| Situation | Behaviour |
|---|---|
| Stale element, or the page is still changing | Re-observe the page and retry once, then ask the user |
| The recipe doesn't fit the site | The model says so and uses the generic tools |
| A gated click without approval | Refused with `approval_required` |
| An action in a payment-locked tab | Refused with `payment_locked` |
| Approval denied | Recorded; the same action can't be retried |
| Rate limit | The existing fallback model is used |
| An origin isn't granted | The task waits with grant instructions |
| Gmail is signed out | Handover to the user |
| Restart while waiting for approval | The task comes back `waiting_for_user` with the approval still pending |

## 6. Testing

**Fixtures.** These live under `tests/fixtures/pages/` and are labelled as fixtures:
- `mail-inbox.html` and `mail-thread.html` mimic Gmail's structure;
- the booking set:
  - `booking-shows.html`;
  - `booking-seats.html` (canvas plus an accessibility picker);
  - `booking-signin.html`;
  - `booking-payment.html` (a Razorpay-like iframe and a "Pay ₹1,200" button);
- `payment-negatives.html` holds pages that mention "pay" but aren't payment pages, such as a pricing table or a "PayPal" article.

**Unit tests:**
- service: the commit-click classifier, the approval lifecycle (approve, deny, single use, survives a restart), the payment lock, the handover transitions and recipe injection;
- extension: the Gmail reader on the fixtures, the payment and handover detectors (positive and negative cases), dialog detection without `role`, and name-from-text.

**End-to-end on fixtures** (Playwright with the real built extension, offline model script):
- the booking flow stops at payment with zero clicks after the lock;
- an unapproved Send is refused.

**Live runs with the user present:**
- Gmail: find, summarise, and reply (the user approves the Send);
- BookMyShow: up to the payment page, signed in by the user.

Results go in `test-plan.md` (new T-WEB rows) and `progress.md`.

## 7. Open items

- **BookMyShow beyond seat selection** (Proceed, sign-in, the payment page) is unverified. The first live run with the user confirms the payment signals, and the detector list may need a BookMyShow-specific host.
- **Gmail's markup changes often.** The selector table is the single place to fix it.
