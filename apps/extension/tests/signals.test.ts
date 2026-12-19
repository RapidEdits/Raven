/** T-WEB-16..18: payment and handover signals in the observation. */
import { afterAll, beforeAll, expect, test } from "vitest";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { textSignalsAllowed } from "../src/content/signals.ts";
import { CONTENT_BUNDLE, FIXTURES, startHarness, type Harness } from "./harness.ts";
import { assertSchema } from "./schema.ts";

let h: Harness;
beforeAll(async () => { h = await startHarness(); });
afterAll(async () => { await h?.close(); });

test("T-WEB-16 payment page is detected from card field, provider iframe and pay button", async () => {
  const obs = await (await h.open("booking-payment.html")).observe();
  assertSchema("page-observation", obs);
  expect(obs.signals?.payment.detected).toBe(true);
  expect(obs.signals?.payment.signals).toEqual(expect.arrayContaining(["field:cc-number", "iframe:razorpay.com", "button:pay"]));
});

test("T-WEB-17 money words alone are not a payment page", async () => {
  const obs = await (await h.open("payment-negatives.html")).observe();
  expect(obs.signals?.payment.detected).toBe(false);
  expect(obs.signals?.handover.detected).toBe(false);
});

test("T-WEB-18 OTP dialog is a handover", async () => {
  const obs = await (await h.open("booking-signin.html")).observe();
  expect(obs.signals?.handover).toMatchObject({ detected: true, kind: "otp" });
});

test("T-WEB-40 a bare Pay button, or a UPI heading with a rupee amount, is a payment page", async () => {
  const bare = await (await h.open("payment-bare-pay.html")).observe();
  expect(bare.signals?.payment).toMatchObject({ detected: true, signals: ["button:pay"] });
  const upi = await (await h.open("payment-upi.html")).observe();
  expect(upi.signals?.payment).toMatchObject({ detected: true, signals: ["heading:upi"] });
});

test("T-WEB-41 a Payment options FAQ without an amount, and Pay attention, are not payment pages", async () => {
  const faq = await (await h.open("payment-faq.html")).observe();
  expect(faq.signals?.payment.detected).toBe(false);
  const neg = await (await h.open("payment-negatives.html")).observe();
  expect(neg.signals?.payment.detected).toBe(false);
});

test("T-WEB-47 BookMyShow seat layout Pay opens checkout behind approval while payment signals still lock", async () => {
  const page = await h.browser.newPage({ viewport: { width: 1000, height: 700 } });
  const html = `<button type="button" aria-label="Open accessibility seat selection">Accessibility</button>
    <button type="button" aria-label="Pay ₹ 840">Pay ₹ 840</button>
    <div role="group" aria-label="Proceed to pay for selected seats">
      <button type="button" aria-label="Pay ₹ 840">Pay ₹ 840</button>
    </div>`;
  await page.route("**/*", (route) => route.fulfill({ contentType: "text/html; charset=utf-8", body: html }));
  const bundle = await readFile(CONTENT_BUNDLE, "utf8");
  const call = (message: object) =>
    page.evaluate((value) => (globalThis as any).__raven.handle(value), { type: "raven", ...message });
  const observe = () => call({ op: "observe", options: { tab_id: "7" } });

  try {
    await page.goto("https://in.bookmyshow.com/movies/pune/seat-layout/ET123/VENUE/42/20261220");
    await page.addScriptTag({ content: bundle });
    const obs = await observe();
    expect(obs.signals.payment).toEqual({ detected: false, signals: [] });
    const target = obs.elements.find((element: { label: string }) => element.label === "Pay ₹ 840");
    const attempt = await call({ op: "act", request: {
      task_id: "test", tab_id: "7", action_id: "a1", snapshot_id: obs.snapshot_id,
      action: "click_element", target_id: target.id, arguments: {},
    } });
    expect(attempt.result).toMatchObject({ status: "blocked", error: { code: "approval_required" } });

    await page.locator("body").evaluate((body) => {
      const card = document.createElement("input");
      card.autocomplete = "cc-number";
      body.append(card);
    });
    expect((await observe()).signals.payment).toEqual({ detected: true, signals: ["field:cc-number"] });
    await page.locator('input[autocomplete="cc-number"]').evaluate((card) => card.remove());
    await page.getByRole("group").evaluate((group) => group.remove());
    expect((await observe()).signals.payment).toEqual({ detected: true, signals: ["button:pay"] });

    await page.goto("https://in.bookmyshow.com/checkout/review");
    await page.addScriptTag({ content: bundle });
    expect((await observe()).signals.payment).toEqual({ detected: true, signals: ["button:pay"] });
  } finally {
    await page.close();
  }
});

test("T-WEB-48 BookMyShow terms and contact hand over, then the order-summary payment view locks", async () => {
  const page = await h.browser.newPage({ viewport: { width: 1000, height: 700 } });
  await page.route("**/*", async (route) => {
    const path = new URL(route.request().url()).pathname;
    const body = path.includes("/seat-layout/")
      ? `<button type="button" aria-label="Pay ₹ 840">Pay ₹ 840</button>
        <section><div>Terms &amp; Conditions</div><button>Cancel</button><button>Accept</button></section>`
      : `<main><h1>Contact Details</h1><input aria-label="Email" autocomplete="email" value="private@example.test">
        <input aria-label="Mobile number" type="tel" autocomplete="tel-national" value="9000000012">
        <button>Submit</button></main>`;
    await route.fulfill({ contentType: "text/html; charset=utf-8", body });
  });
  const bundle = await readFile(CONTENT_BUNDLE, "utf8");
  const observe = () => page.evaluate(() =>
    (globalThis as any).__raven.handle({ type: "raven", op: "observe", options: { tab_id: "7" } }));

  try {
    await page.goto("https://in.bookmyshow.com/movies/pune/seat-layout/ET123/VENUE/42/20261220");
    await page.addScriptTag({ content: bundle });
    const terms = await observe();
    assertSchema("page-observation", terms);
    expect(terms.signals.payment.detected).toBe(false);
    expect(terms.signals.handover).toMatchObject({ detected: true, kind: "terms" });

    await page.goto("https://in.bookmyshow.com/order-summary/ET123/VENUE");
    await page.addScriptTag({ content: bundle });
    const contact = await observe();
    assertSchema("page-observation", contact);
    expect(contact.signals.payment.detected).toBe(false);
    expect(contact.signals.handover).toMatchObject({ detected: true, kind: "contact" });
    expect(JSON.stringify(contact)).not.toMatch(/private@example\.test|9000000012/);

    await page.locator("main").evaluate((main) => {
      main.innerHTML = "<h2>UPI</h2><p>Total ₹840</p><button>Pay ₹840</button>";
    });
    const payment = await observe();
    expect(payment.signals.handover.detected).toBe(false);
    expect(payment.signals.payment).toMatchObject({ detected: true, signals: ["button:pay", "heading:upi"] });
  } finally {
    await page.close();
  }
});

test("T-WEB-44 text signals are off on Gmail; structural ones stay (helper)", () => {
  expect(textSignalsAllowed("mail.google.com")).toBe(false);
  expect(textSignalsAllowed("MAIL.GOOGLE.COM")).toBe(false);
  expect(textSignalsAllowed("in.bookmyshow.com")).toBe(true);
  expect(textSignalsAllowed("google.com")).toBe(true);
});

test("T-WEB-45 a receipt email in Gmail (UPI heading, ₹1,200, Pay now, Enter OTP) is neither payment nor handover", async () => {
  // Off Gmail the same page trips the text signals, so the fixture really carries them.
  const local = await (await h.open("mail-receipt.html")).observe();
  expect(local.signals?.payment.detected).toBe(true);
  expect(local.signals?.handover).toMatchObject({ detected: true, kind: "otp" });

  // Served as https://mail.google.com (intercepted in the browser; nothing leaves the machine).
  const page = await h.browser.newPage({ viewport: { width: 1000, height: 700 } });
  const html = await readFile(resolve(FIXTURES, "mail-receipt.html"));
  await page.route("**/*", (route) => route.fulfill({ status: 200, contentType: "text/html; charset=utf-8", body: html }));
  await page.goto("https://mail.google.com/mail/u/0/#inbox/receipt", { waitUntil: "load" });
  await page.addScriptTag({ content: await readFile(CONTENT_BUNDLE, "utf8") });
  const observe = () => page.evaluate(() => (globalThis as any).__raven.handle({ type: "raven", op: "observe", options: { tab_id: "7" } }));
  let obs = await observe();
  expect(obs.url).toMatch(/^https:\/\/mail\.google\.com\//);
  expect(obs.signals.payment).toEqual({ detected: false, signals: [] });
  expect(obs.signals.handover).toEqual({ detected: false });

  // Structural signals still count on Gmail: a visible password field is a sign-in handover.
  await page.evaluate(() => { const i = document.createElement("input"); i.type = "password"; document.body.append(i); });
  obs = await observe();
  expect(obs.signals.handover).toMatchObject({ detected: true, kind: "sign_in" });
  await page.close();
});
