/** T-WEB-22..26 and T-WEB-29: Gmail reader on Gmail-like fixtures (structure mimic, not real Gmail). */
import { afterAll, beforeAll, expect, test } from "vitest";
import { startHarness, type Harness } from "./harness.ts";

let h: Harness;
beforeAll(async () => { h = await startHarness(); });
afterAll(async () => { await h?.close(); });

test("T-WEB-29 list mode reads rows with unread and attachment flags", async () => {
  const f = await h.open("mail-inbox.html");
  const out = await f.page.evaluate(() => (window as any).__raven.handle({ type: "raven", op: "gmail_read" }));
  expect(out.mode).toBe("list");
  expect(out.rows[0]).toMatchObject({ sender: "HR Team", sender_email: "hr@corp.test", subject: "Leave policy update", unread: true });
  expect(out.rows[1]).toMatchObject({ subject: "Team lunch", attachment: true, unread: false });
});
test("T-WEB-22 thread mode caps bodies at 8 KB and marks truncation", async () => {
  const f = await h.open("mail-thread.html");
  const out = await f.page.evaluate(() => (window as any).__raven.handle({ type: "raven", op: "gmail_read" }));
  expect(out.mode).toBe("thread");
  expect(out.messages[1].body.length).toBeLessThanOrEqual(8192);
  expect(out.messages[1].truncated).toBe(true);
  expect(out.messages[0].to).toEqual([{ name: "Me", email: "me@corp.test" }, { name: "Lena", email: "lena@corp.test" }]);
  expect(out.messages[1].to).toEqual([]);
});
test("T-WEB-23 a non-Gmail page reports unsupported_layout", async () => {
  const f = await h.open("form.html");
  const out = await f.page.evaluate(() => (window as any).__raven.handle({ type: "raven", op: "gmail_read" }));
  expect(out.error.code).toBe("unsupported_layout");
});
test("T-WEB-24 list row element_id is clickable in the current snapshot", async () => {
  const f = await h.open("mail-inbox.html");
  const out = await f.page.evaluate(() => (window as any).__raven.handle({ type: "raven", op: "gmail_read" }));
  expect(out.rows.every((r: any) => /^e[0-9]+$/.test(r.element_id))).toBe(true);
  const r = await f.act({ action: "click_element", target_id: out.rows[0].element_id, snapshot_id: out.snapshot_id });
  expect(r.result.status).toBe("succeeded");
  expect(await f.page.textContent("#opened")).toBe("Opened: Leave policy update");
});
test("T-WEB-25 a changed row subject makes the row id stale instead of opening another email", async () => {
  const f = await h.open("mail-inbox.html");
  const out = await f.page.evaluate(() => (window as any).__raven.handle({ type: "raven", op: "gmail_read" }));
  await f.page.evaluate(() => { document.querySelector("tr.zA .bog")!.textContent = "Different email"; });
  const r = await f.act({ action: "click_element", target_id: out.rows[0].element_id, snapshot_id: out.snapshot_id });
  expect(r.result.status).toBe("stale");
  expect(await f.page.textContent("#opened")).toBe("");
});
test("T-WEB-26 after observe_page, the row id opens the row, not its checkbox or star", async () => {
  const f = await h.open("mail-inbox.html");
  await f.observe();
  const out = await f.page.evaluate(() => (window as any).__raven.handle({ type: "raven", op: "gmail_read" }));
  const r = await f.act({ action: "click_element", target_id: out.rows[0].element_id, snapshot_id: out.snapshot_id });
  expect(r.result.status).toBe("succeeded");
  expect(await f.page.textContent("#opened")).toBe("Opened: Leave policy update");
  expect(await f.page.isChecked("tr.zA input[type=checkbox]")).toBe(false);
  expect(await f.page.getAttribute("tr.zA [role=checkbox]", "aria-checked")).toBe("false");
});
