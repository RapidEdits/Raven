/** T-ACT-01 .. T-ACT-12: fill / click / select / verify, stale and blocked targets, paging, scrolling. */

import { afterAll, beforeAll, describe, expect, test } from "vitest";
import { startHarness, type Harness } from "./harness.ts";
import { assertSchema } from "./schema.ts";

let h: Harness;
beforeAll(async () => { h = await startHarness(); });
afterAll(async () => { await h?.close(); });

describe("fill / click / verify workflow", () => {
  test("T-ACT-01 fill, select, check and submit a form; every step verified and re-observed", async () => {
    const f = await h.open("form.html");
    let obs = await f.observe();

    let r = await f.act({ action: "fill_element", target_id: f.id(obs, "Full name"), arguments: { text: "Asha Rao" } });
    assertSchema("action-result", r.result);
    expect(r.result).toMatchObject({ status: "succeeded", error: null, evidence: { verified: true, observed_value: "Asha Rao" } });
    expect(r.result.next_snapshot_id).toBe(r.observation!.snapshot_id);
    obs = r.observation!;
    expect(obs.elements.find((e) => e.label === "Full name")!.value).toBe("Asha Rao");

    r = await f.act({ action: "fill_element", target_id: f.id(obs, "Email address"), arguments: { text: "asha@example.com" } });
    expect(r.result.status).toBe("succeeded");
    obs = r.observation!;

    r = await f.act({ action: "select_option", target_id: f.id(obs, "Country"), arguments: { option: "united kingdom" } });
    expect(r.result).toMatchObject({ status: "succeeded", evidence: { selected: "United Kingdom", value: "uk", verified: true } });
    obs = r.observation!;

    r = await f.act({ action: "click_element", target_id: f.id(obs, "I agree to the terms") });
    expect(r.result).toMatchObject({ status: "succeeded", evidence: { state_before: "unchecked", state_after: "checked" } });
    obs = r.observation!;

    r = await f.act({ action: "click_element", target_id: f.id(obs, "Send"), approved: true });
    assertSchema("action-result", r.result);
    expect(r.result).toMatchObject({ status: "succeeded", evidence: { consequential: true } });
    expect(r.observation!.content.text).toContain(
      "Submitted: name=Asha Rao; email=asha@example.com; country=uk; terms=true",
    );
  });

  test("T-ACT-02 fill updates framework state through input events, not just the DOM value", async () => {
    const f = await h.open("framework.html");
    let obs = await f.observe();
    let r = await f.act({ action: "fill_element", target_id: f.id(obs, "Search query"), arguments: { text: "ultrabook" } });
    expect(r.result.status).toBe("succeeded");
    expect(await f.page.textContent("#state")).toBe("ultrabook");
    obs = r.observation!;
    r = await f.act({ action: "click_element", target_id: f.id(obs, "Search") });
    expect(r.result.status).toBe("succeeded");
    expect(await f.page.textContent("#out")).toBe("Results for ultrabook");
  });

  test("T-ACT-03 click in shadow DOM and fill in a same-origin frame", async () => {
    const f = await h.open("structure.html");
    let obs = await f.observe();
    let r = await f.act({ action: "click_element", target_id: f.id(obs, "Shadow action") });
    expect(r.result.status).toBe("succeeded");
    expect(await f.page.evaluate(() => document.getElementById("card")!.shadowRoot!.getElementById("shadow-out")!.textContent)).toBe("shadow clicked");
    obs = r.observation!;
    r = await f.act({ action: "fill_element", target_id: f.id(obs, "Frame field"), arguments: { text: "inside frame" } });
    expect(r.result).toMatchObject({ status: "succeeded", evidence: { verified: true } });
    expect(await f.page.frameLocator("#same").locator("#inner").inputValue()).toBe("inside frame");
  });

  test("T-ACT-04 expand reveals hidden content, which then appears in the next observation", async () => {
    const f = await h.open("structure.html");
    let obs = await f.observe();
    expect(obs.elements.find((e) => e.label === "Panel link")).toBeUndefined();
    const r = await f.act({ action: "click_element", target_id: f.id(obs, "Show panel") });
    expect(r.result).toMatchObject({ status: "succeeded", evidence: { state_before: "collapsed", state_after: "expanded" } });
    obs = r.observation!;
    expect(obs.elements.find((e) => e.label === "Panel link")).toMatchObject({ role: "link" });
  });
});

describe("stale and blocked targets", () => {
  test("T-ACT-05 an action on a superseded snapshot is stale", async () => {
    const f = await h.open("form.html");
    const first = await f.observe();
    await f.observe();
    const r = await f.act({ action: "fill_element", snapshot_id: first.snapshot_id, target_id: f.id(first, "Full name"), arguments: { text: "x" } });
    assertSchema("action-result", r.result);
    expect(r.result).toMatchObject({ status: "stale", error: { code: "snapshot_superseded", retryable: true } });
    expect(await f.page.inputValue("#name")).toBe("");
  });

  test("T-ACT-06 a replaced node is stale even within the current snapshot", async () => {
    const f = await h.open("structure.html");
    const obs = await f.observe();
    const oldId = f.id(obs, "Old button");
    await f.page.evaluate(() => document.getElementById("replace")!.click()); // page changes behind Raven's back
    const r = await f.act({ action: "click_element", target_id: oldId });
    expect(r.result).toMatchObject({ status: "stale", error: { code: "element_detached" } });
  });

  test("T-ACT-07 an element whose label changed is stale; unknown IDs are stale", async () => {
    const f = await h.open("framework.html");
    const obs = await f.observe();
    await f.page.evaluate(() => { document.getElementById("go")!.textContent = "Delete everything"; });
    let r = await f.act({ action: "click_element", target_id: f.id(obs, "Search") });
    expect(r.result).toMatchObject({ status: "stale", error: { code: "element_changed" } });
    r = await f.act({ action: "click_element", target_id: "e9999" });
    expect(r.result).toMatchObject({ status: "stale", error: { code: "unknown_element" } });
    expect(await f.page.textContent("#out")).toBe("");
  });

  test("T-ACT-08 disabled, covered and sensitive targets are blocked before anything happens", async () => {
    const f = await h.open("form.html");
    const obs = await f.observe();
    let r = await f.act({ action: "click_element", target_id: f.id(obs, "Archived option") });
    expect(r.result).toMatchObject({ status: "blocked", error: { code: "disabled" } });
    r = await f.act({ action: "fill_element", target_id: f.id(obs, "Password"), arguments: { text: "hunter2" } });
    expect(r.result).toMatchObject({ status: "blocked", error: { code: "sensitive_field" } });
    expect(await f.page.inputValue("#password")).toBe("PASSWORD_VALUE_SHOULD_NOT_APPEAR");

    const s = await h.open("structure.html");
    const sobs = await s.observe();
    r = await s.act({ action: "click_element", target_id: s.id(sobs, "Covered button") });
    expect(r.result).toMatchObject({ status: "blocked", error: { code: "obscured" } });
    expect(String(r.result.evidence.obscured_by)).toMatch(/div#overlay/);
  });

  test("T-ACT-09 invalid requests fail cleanly", async () => {
    const f = await h.open("form.html");
    const obs = await f.observe();
    let r = await f.act({ action: "fill_element", target_id: f.id(obs, "Full name"), arguments: {} });
    expect(r.result).toMatchObject({ status: "failed", error: { code: "bad_request" } });
    r = await f.act({ action: "select_option", target_id: f.id(obs, "Country"), arguments: { option: "Atlantis" } });
    expect(r.result).toMatchObject({ status: "failed", error: { code: "option_not_found" } });
    expect(r.result.evidence.options).toContain("India");
    r = await f.act({ action: "fill_element", target_id: f.id(obs, "Send"), arguments: { text: "x" } });
    expect(r.result).toMatchObject({ status: "failed", error: { code: "action_not_supported" } });
    r = await f.act({ action: "navigate", arguments: { url: "https://example.com" } });
    expect(r.result).toMatchObject({ status: "failed", error: { code: "background_only" } });
    assertSchema("action-result", r.result);
  });
});

describe("paging and scrolling", () => {
  test("T-ACT-10 extract_table pages through all rows", async () => {
    const f = await h.open("table.html");
    const obs = await f.observe();
    let r = await f.act({ action: "extract_table", target_id: obs.content.tables[0].id, arguments: { offset: 0, limit: 100 } });
    expect(r.result).toMatchObject({ status: "succeeded", evidence: { total_rows: 120, next_offset: 100 } });
    expect((r.result.evidence.rows as unknown[]).length).toBe(100);
    r = await f.act({ action: "extract_table", target_id: "t1", arguments: { offset: 100, limit: 100 } });
    expect(r.result.evidence).toMatchObject({ next_offset: null });
    expect((r.result.evidence.rows as string[][]).at(-1)).toEqual(["Model 120", "100000", "2.20"]);
  });

  test("T-ACT-11 expand_region pages past the element cap and lists a subtree", async () => {
    const f = await h.open("form.html");
    await f.page.evaluate(() => {
      for (let i = 0; i < 350; i++) document.body.insertAdjacentHTML("beforeend", `<button>Extra ${i}</button>`);
    });
    const obs = await f.observe();
    let r = await f.act({ action: "expand_region", arguments: { offset: 300, limit: 100 } });
    const total = r.result.evidence.total as number;
    expect(total).toBeGreaterThan(350);
    expect((r.result.evidence.elements as { label: string }[]).at(-1)!.label).toBe("Extra 349");
    const form = obs.elements.find((e) => e.role === "form")!;
    r = await f.act({ action: "expand_region", target_id: form.id });
    const inForm = (r.result.evidence.elements as { label: string }[]).map((e) => e.label);
    expect(inForm).toContain("Full name");
    expect(inForm).not.toContain("Extra 0");
  });

  test("T-ACT-12 scrolling triggers lazy loading; new items show up in the next observation", async () => {
    const f = await h.open("structure.html");
    let obs = await f.observe();
    expect(obs.elements.some((e) => e.label.startsWith("Loaded item"))).toBe(false);
    let loaded = false;
    for (let i = 0; i < 10 && !loaded; i++) {
      const r = await f.act({ action: "scroll_page", arguments: { direction: "down" } });
      assertSchema("action-result", r.result);
      obs = r.observation!;
      loaded = obs.elements.some((e) => e.label.startsWith("Loaded item"));
      if (r.result.evidence.at_end) break;
    }
    expect(loaded).toBe(true);
    const r = await f.act({ action: "scroll_page", arguments: { direction: "down", amount: 100000 } });
    const end = await f.act({ action: "scroll_page", arguments: { direction: "down" } });
    expect(r.result.status).toBe("succeeded");
    expect(end.result).toMatchObject({ status: "uncertain", evidence: { moved_px: 0, at_end: true } });
  });
});

describe("navigation caused by a click", () => {
  test("T-ACT-13 a form submission that loads a new document is reported as navigation, not a stale success", async () => {
    const f = await h.open("search.html");
    let obs = await f.observe();
    let r = await f.act({ action: "fill_element", target_id: f.id(obs, "Search the encyclopedia"), arguments: { text: "turing" } });
    obs = r.observation!;
    r = await f.act({ action: "click_element", target_id: f.id(obs, "Search"), approved: true });
    assertSchema("action-result", r.result);
    // The page cannot observe a document that does not exist yet: it must say a navigation is under way,
    // and must not hand back an observation of the old page.
    expect(r.result).toMatchObject({ status: "uncertain", evidence: { navigation_expected: true, consequential: true } });
    expect(r.result.next_snapshot_id).toBeNull();
    expect(r.observation).toBeUndefined();
    await f.page.waitForURL(/slow-result\.html\?q=turing/);
    expect(await f.page.textContent("#query")).toBe("You searched for turing");
  });

  test("T-ACT-14 a form whose submit handler prevents navigation is still verified in place", async () => {
    const f = await h.open("form.html");
    let obs = await f.observe();
    const r = await f.act({ action: "click_element", target_id: f.id(obs, "Send"), approved: true });
    expect(r.result).toMatchObject({ status: "succeeded" });
    expect(r.result.evidence.navigation_expected).toBeUndefined();
    expect(r.observation!.content.text?.some((t) => t.startsWith("Submitted:"))).toBe(true);
  });
});

describe("tab not visibly rendered (minimized or hidden window)", () => {
  test("T-ACT-15 with no viewport to hit-test, clicks still run and scrolling still moves", async () => {
    const f = await h.open("framework.html");
    let obs = await f.observe();
    let r = await f.act({ action: "fill_element", target_id: f.id(obs, "Search query"), arguments: { text: "laptops" } });
    obs = r.observation!;
    await f.page.setViewportSize({ width: 1, height: 1 }); // element centres now fall outside the viewport
    r = await f.act({ action: "click_element", target_id: f.id(obs, "Search") });
    expect(r.result.status).toBe("succeeded");
    expect(String(r.result.evidence.hit_test)).toMatch(/^unavailable/);
    expect(await f.page.textContent("#out")).toBe("Results for laptops");

    const s = await h.open("structure.html");
    await s.observe();
    await s.page.setViewportSize({ width: 1, height: 1 });
    const sc = await s.act({ action: "scroll_page", arguments: { direction: "down" } });
    expect(sc.result.status).toBe("succeeded");
    expect(sc.result.evidence.moved_px as number).toBeGreaterThan(100);
  });
});

describe("late first click", () => {
  test("T-WEB-20 a click that changes nothing is retried once after the page settles", async () => {
    const f = await h.open("bms-like.html");
    const obs = await f.observe();
    const { result } = await f.act({ action: "click_element", target_id: f.id(obs, "Late button"), snapshot_id: obs.snapshot_id });
    expect(result.status).toBe("succeeded");
    expect(result.evidence).toMatchObject({ retried: true });
    expect(await f.page.textContent("#out")).toBe("clicked");
  });

  test("T-WEB-21 a commit-word click that changes nothing is never retried", async () => {
    const f = await h.open("bms-like.html");
    const obs = await f.observe();
    const { result } = await f.act({ action: "click_element", target_id: f.id(obs, "Book now"), snapshot_id: obs.snapshot_id,
      approved: true });
    expect(result.status).toBe("uncertain"); // dispatched once (approved), not refused
    expect(result.evidence).not.toHaveProperty("retried");
    expect(await f.page.textContent("#out2")).toBe("");
  });
});

describe("commit gate in the page (defence in depth)", () => {
  test("T-WEB-33 a commit click without approved is refused before any handler runs; approved: true clicks it", async () => {
    const f = await h.open("form.html");
    let obs = await f.observe();
    let r = await f.act({ action: "click_element", target_id: f.id(obs, "Send") });
    assertSchema("action-result", r.result);
    expect(r.result).toMatchObject({ status: "blocked", error: { code: "approval_required" } });
    expect(await f.page.textContent("#result")).toBe("");                       // the submit handler never ran

    const b = await h.open("bms-like.html");                                     // a commit-word button outside a form
    const bobs = await b.observe();
    const rb = await b.act({ action: "click_element", target_id: b.id(bobs, "Book now") });
    expect(rb.result).toMatchObject({ status: "blocked", error: { code: "approval_required" } });

    obs = await f.observe();
    r = await f.act({ action: "click_element", target_id: f.id(obs, "Send"), approved: true });
    expect(r.result).toMatchObject({ status: "succeeded", evidence: { consequential: true } });
    expect(await f.page.textContent("#result")).toMatch(/^Submitted:/);
  });
});
