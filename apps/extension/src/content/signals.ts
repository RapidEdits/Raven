/** Payment and handover detection (spec §3.4, §3.5). Runs on every observation; false positives stop safely. */
const PAY_HOSTS = ["stripe.com", "razorpay.com", "payu.in", "paytm.in", "juspay.in", "cashfree.com", "billdesk.com", "ccavenue.com", "phonepe.com"];
const CARD_AC = /^(cc-number|cc-csc|cc-exp(-month|-year)?)$/;
const CARD_LABEL = /\b(card number|cvv|cvc|expiry|expiration)\b/i;
/** A button whose whole text is "Pay", or "Pay " + an amount or a payment word. "Pay attention" never matches. */
const PAY_BUTTON = /^\s*pay(\s*$|\s*(₹|\d)|\s+(rs\b|rs\.|inr\b|now\b|securely\b|with\b|using\b|via\b))/i;
/** A UPI / card / net-banking step heading counts only with a rupee amount on the page (spec 3.4). */
const PAY_HEADING = /\b(UPI|credit card|debit card|card details|net ?banking|payment options?)\b/i;
const AMOUNT = /₹\s?\d|Rs\.?\s?\d|INR\s?\d/;
const PAY_URL = /(\/payments?(?=[/.]|$)|checkout\/pay|\/pay\/)/i;
const BMS_SEAT_LAYOUT = /^\/movies\/[^/]+\/seat-layout\/[^/]+\/[^/]+\/[^/]+\/\d{8}\/?$/i;
const BMS_ORDER_SUMMARY = /^\/order-summary\/[^/]+\/[^/]+\/?$/i;
const BMS_SEAT_CHECKOUT = '[role="group"][aria-label="Proceed to pay for selected seats"] button[type="button"][aria-label]';
const BMS_SEAT_PRICE = /^pay\s*₹\s*\d[\d,.]*\s*$/i;
const BMS_CONTACT_EMAIL = 'input[autocomplete~="email"]';
const BMS_CONTACT_PHONE = 'input[autocomplete~="tel"], input[autocomplete~="tel-national"]';

export function isBookingContactField(el: Element): boolean {
  const page = el.ownerDocument.location;
  return page?.hostname === "in.bookmyshow.com" && BMS_ORDER_SUMMARY.test(page.pathname)
    && el.matches(`${BMS_CONTACT_EMAIL}, ${BMS_CONTACT_PHONE}`);
}

function visible(el: Element): boolean {
  const r = (el as HTMLElement).getBoundingClientRect?.();
  return !!r && r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden";
}
const hostOf = (src: string) => { try { return new URL(src, location.href).hostname.toLowerCase(); } catch { return ""; } };
const matchHost = (host: string, list: string[]) => list.find((h) => host === h || host.endsWith("." + h));

export interface PageSignals {
  payment: { detected: boolean; signals: string[] };
  handover: { detected: boolean; kind?: "sign_in" | "otp" | "captcha" | "terms" | "contact"; reason?: string };
}

/** Hosts whose page text is other people's content (email bodies): text-based signals there would let any receipt
 * or "Enter OTP" email stop the task. Only structural signals (fields, provider/captcha iframes) count there. */
const TEXT_SIGNAL_BLOCKED_HOSTS = new Set(["mail.google.com"]);

export function textSignalsAllowed(hostname: string): boolean {
  return !TEXT_SIGNAL_BLOCKED_HOSTS.has(hostname.toLowerCase());
}

export function detectSignals(doc: Document = document, hostname: string = location.hostname): PageSignals {
  const pay: string[] = [];
  const textOk = textSignalsAllowed(hostname);
  const bodyText = doc.body?.innerText ?? "";
  const buttons = textOk ? Array.from(doc.querySelectorAll("button,[role=button],input[type=submit]")).filter(visible) : [];
  const buttonText = (button: Element) => ((button as HTMLInputElement).value || button.textContent || "").trim();
  const bms = hostname.toLowerCase() === "in.bookmyshow.com";
  const bmsSeatLayout = bms && BMS_SEAT_LAYOUT.test(location.pathname);
  const bmsTerms = bmsSeatLayout && /\bterms\s*(?:&|and)\s*conditions\b/i.test(bodyText)
    && buttons.some((button) => /^accept$/i.test(buttonText(button)))
    && buttons.some((button) => /^cancel$/i.test(buttonText(button)));
  for (const input of Array.from(doc.querySelectorAll("input"))) {
    if (!visible(input)) continue;
    const ac = (input.getAttribute("autocomplete") ?? "").toLowerCase().trim();
    const label = [input.getAttribute("aria-label"), input.getAttribute("name"), ...Array.from(input.labels ?? []).map((l) => l.textContent)].join(" ");
    if (CARD_AC.test(ac) || CARD_LABEL.test(label)) { pay.push("field:cc-number"); break; }
  }
  for (const f of Array.from(doc.querySelectorAll("iframe"))) {
    const m = matchHost(hostOf(f.getAttribute("src") ?? ""), PAY_HOSTS);
    if (m) { pay.push(`iframe:${m}`); break; }
  }
  const urlHost = matchHost(hostname.toLowerCase(), PAY_HOSTS);
  if (urlHost) pay.push(`url:${urlHost}`);
  else if (PAY_URL.test(location.pathname)) pay.push(`url:${location.pathname.match(PAY_URL)![1]}`);
  // BookMyShow labels both copies of its seat-map checkout button "Pay ₹ …".
  // The commit gate still requires approval, and independent payment signals still apply.
  const seatCheckoutLabel = bmsSeatLayout
    ? doc.querySelector(BMS_SEAT_CHECKOUT)?.getAttribute("aria-label")
    : null;
  for (const button of buttons) {
    const label = button.getAttribute("aria-label") ?? "";
    // The duplicate outside the seat picker stays mounted behind the cinema terms dialog.
    if (BMS_SEAT_PRICE.test(label) && button.matches('button[type="button"]') && !button.closest("form")
        && (label === seatCheckoutLabel || bmsTerms)) continue;
    if (PAY_BUTTON.test(buttonText(button))) { pay.push("button:pay"); break; }
  }
  for (const hd of textOk ? Array.from(doc.querySelectorAll("h1,h2,h3,h4,[role=heading]")) : []) {
    const m = (hd.textContent ?? "").match(PAY_HEADING);
    if (m && visible(hd) && AMOUNT.test(bodyText)) {
      pay.push(`heading:${m[1].toLowerCase().replace(/\s+/g, "_")}`);
      break;
    }
  }

  let handover: PageSignals["handover"] = { detected: false };
  const vis = (sel: string) => Array.from(doc.querySelectorAll(sel)).some(visible);
  if (Array.from(doc.querySelectorAll("iframe")).some((f) => /recaptcha|hcaptcha/.test(f.getAttribute("src") ?? "") && visible(f)))
    handover = { detected: true, kind: "captcha", reason: "CAPTCHA needs you" };
  else if (vis('input[autocomplete="one-time-code"]') || (textOk && /\b(enter|verify) otp\b/i.test(bodyText)))
    handover = { detected: true, kind: "otp", reason: "One-time code needed" };
  else if (vis('input[type="password"]'))
    handover = { detected: true, kind: "sign_in", reason: "Sign-in needed" };
  else if (bmsTerms)
    handover = { detected: true, kind: "terms", reason: "Review the cinema's terms in Chrome" };
  else if (bms && BMS_ORDER_SUMMARY.test(location.pathname) && /\bcontact details\b/i.test(bodyText)
      && vis(BMS_CONTACT_EMAIL) && vis(BMS_CONTACT_PHONE))
    handover = { detected: true, kind: "contact", reason: "Enter and submit your contact details in Chrome" };

  return { payment: { detected: pay.length > 0, signals: pay }, handover };
}
