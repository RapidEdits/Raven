/**
 * T-WEB-28. FIXTURE GENERATOR (also a test): observes each booking fixture through the built content bundle and saves the
 * real PageObservation, including its `signals`, to tests/fixtures/observations/booking-*.json. The Python
 * end-to-end test (services/agent/tests/test_booking_flow.py) replays these files.
 * These are recordings of Raven's own mock pages, not of any real site. The assertions guard the content, so a
 * regression in the extractor or the signals fails here instead of silently re-recording bad data.
 */
import { mkdir, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { afterAll, beforeAll, expect, test } from "vitest";
import { FIXTURES, startHarness, type Harness } from "./harness.ts";
import { assertSchema } from "./schema.ts";

const OUT = resolve(FIXTURES, "../observations");
let h: Harness;
beforeAll(async () => { h = await startHarness(); await mkdir(OUT, { recursive: true }); });
afterAll(async () => { await h?.close(); });

async function save(name: string, obs: unknown) {
  // Loopback ports change per run; keep the recordings stable.
  // Per-run values (loopback port, snapshot id, timestamp, tab id) are fixed so the files are byte-stable.
  const fixed = { ...(obs as object), snapshot_id: "snap-fixture", observed_at: "2026-12-05T00:00:00.000Z", tab_id: "7" };
  const text = JSON.stringify(fixed, null, 2).replaceAll(`http://127.0.0.1:${h.port}`, "https://fixture.test");
  await writeFile(resolve(OUT, `${name}.json`), text + "\n", "utf8");
}
const labels = (o: { elements: { label: string }[] }) => o.elements.map((e) => e.label);

test("record booking-shows, booking-seats and the accessibility picker", async () => {
  const shows = await (await h.open("booking-shows.html")).observe();
  assertSchema("page-observation", shows);
  expect(labels(shows)).toEqual(expect.arrayContaining(["7:30 PM", "9:45 PM"]));
  await save("booking-shows", shows);

  const f = await h.open("booking-seats.html");
  const seats = await f.observe();
  expect(labels(seats)).toContain("Open accessibility seat selection");
  expect(labels(seats)).not.toContain("Proceed");
  await save("booking-seats", seats);

  const r = await f.act({ action: "click_element", target_id: f.id(seats, "Open accessibility seat selection") });
  expect(r.result.status).toBe("succeeded");
  const picker = await f.observe();
  assertSchema("page-observation", picker);
  expect(labels(picker)).toEqual(expect.arrayContaining(
    ["Quantity", "Category", "Row", "Select seat 07 in row C", "Select seat 08 in row C", "Proceed"]));
  await save("booking-seats-a11y", picker);
});

test("record booking-signin (handover) and booking-payment (payment lock)", async () => {
  const signin = await (await h.open("booking-signin.html")).observe();
  assertSchema("page-observation", signin);
  expect(signin.signals?.handover).toMatchObject({ detected: true, kind: "otp" });
  expect(signin.signals?.payment.detected).toBe(false);
  await save("booking-signin", signin);

  const pay = await (await h.open("booking-payment.html")).observe();
  assertSchema("page-observation", pay);
  expect(pay.signals?.payment.detected).toBe(true);
  expect(pay.signals?.payment.signals).toEqual(expect.arrayContaining(["field:cc-number", "iframe:razorpay.com", "button:pay"]));
  await save("booking-payment", pay);
});
