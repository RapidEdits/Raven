/** T-EXT-01 .. T-EXT-10: observation extraction on deterministic fixtures, in real Chrome. */

import { afterAll, beforeAll, describe, expect, test } from "vitest";
import { startHarness, type Harness } from "./harness.ts";
import { assertSchema } from "./schema.ts";
import type { PageObservation } from "../../../packages/contracts/src/index.ts";

let h: Harness;
beforeAll(async () => { h = await startHarness(); });
afterAll(async () => { await h?.close(); });

const byLabel = (obs: PageObservation, label: string) =>
  obs.elements.find((e) => e.label.toLowerCase() === label.toLowerCase());

describe("form fixture", () => {
  test("T-EXT-01 observation matches the schema and carries snapshot context", async () => {
    const f = await h.open("form.html");
    const obs = await f.observe({ document_generation: 3 });
    assertSchema("page-observation", obs);
    expect(obs.schema_version).toBe("1.0");
    expect(obs.tab_id).toBe("7");
    expect(obs.document_generation).toBe(3);
    expect(obs.snapshot_id).toMatch(/^s3\./);
    expect(obs.title).toBe("Fixture: contact form");
    expect(obs.content.headings).toContain("h1: Contact us");
    expect(obs.content.text?.some((t) => t.includes("readable page text"))).toBe(true);
  });

  test("T-EXT-02 labels come from for=, wrapping label, aria-label and placeholder; roles and actions are right", async () => {
    const f = await h.open("form.html");
    const obs = await f.observe();
    expect(byLabel(obs, "Full name")).toMatchObject({ role: "textbox", actions: ["fill"], value: "" });
    expect(byLabel(obs, "Email address")).toMatchObject({ role: "textbox" });
    expect(byLabel(obs, "Phone number")).toMatchObject({ role: "textbox" });
    expect(byLabel(obs, "City")).toMatchObject({ role: "textbox" });
    expect(byLabel(obs, "Country")).toMatchObject({
      role: "combobox", actions: ["select"], value: "Choose…",
      options: ["Choose…", "India", "United Kingdom", "United States"],
    });
    expect(byLabel(obs, "I agree to the terms")).toMatchObject({ role: "checkbox", actions: ["click"], value: "unchecked" });
    expect(byLabel(obs, "Archived option")).toMatchObject({ role: "button", enabled: false });
    expect(byLabel(obs, "Send")).toMatchObject({ role: "button", enabled: true, actions: ["click"] });
    // Controls belong to their form.
    const form = obs.elements.find((e) => e.role === "form")!;
    expect(form.label).toBe("Contact form");
    expect(byLabel(obs, "Full name")!.parent).toBe(form.id);
  });

  test("T-EXT-03 secrets, scripts, styles and hidden inputs never appear", async () => {
    const f = await h.open("form.html");
    const obs = await f.observe();
    const json = JSON.stringify(obs);
    for (const s of ["PASSWORD_VALUE", "HIDDEN_TOKEN", "SCRIPT_SECRET", "STYLE_SECRET"]) expect(json).not.toContain(s);
    expect(byLabel(obs, "Password")).toMatchObject({ role: "textbox", value: null });
    expect(obs.completeness.omitted).toContainEqual({ region: 'textbox "Password" value', reason: "sensitive" });
  });
});

describe("submit flag", () => {
  test("T-EXT-SUBMIT form submit button carries submit:true; other controls omit the key", async () => {
    const f = await h.open("form.html");
    const obs = await f.observe();
    assertSchema("page-observation", obs);
    expect(byLabel(obs, "Send")).toMatchObject({ role: "button", submit: true });
    const plain = byLabel(obs, "Archived option")!; // type=button
    expect("submit" in plain).toBe(false);
    expect("submit" in byLabel(obs, "Full name")!).toBe(false);
  });
});

describe("structure fixture", () => {
  test("T-EXT-04 shadow DOM and same-origin frames are extracted; cross-origin frames and canvas are reported", async () => {
    const f = await h.open(`structure.html?xo=${h.crossPort}`);
    await f.page.waitForFunction(() => (document.getElementById("cross") as HTMLIFrameElement).src !== "");
    const obs = await f.observe();
    assertSchema("page-observation", obs);
    expect(byLabel(obs, "Shadow action")).toMatchObject({ role: "button", actions: ["click"] });
    expect(obs.content.text).toContain("Inside shadow");
    expect(byLabel(obs, "Frame field")).toMatchObject({ role: "textbox", actions: ["fill"] });
    const omitted = obs.completeness.omitted ?? [];
    expect(omitted).toContainEqual({ region: `iframe http://127.0.0.1:${h.crossPort}`, reason: "cross_origin_frame" });
    expect(omitted.find((o) => o.reason === "canvas")?.region).toMatch(/canvas#chart 300x120/);
    expect(omitted.find((o) => o.reason === "virtualised")?.region).toMatch(/shows 3 of 1000 items/);
  });

  test("T-EXT-05 hidden controls are excluded and counted; disclosure state is reported", async () => {
    const f = await h.open("structure.html");
    const obs = await f.observe();
    expect(byLabel(obs, "Invisible one")).toBeUndefined();
    expect(byLabel(obs, "Inner action")).toBeUndefined(); // inside closed <details>
    expect(byLabel(obs, "Panel link")).toBeUndefined(); // inside [hidden]
    expect(obs.completeness.omitted?.find((o) => o.reason === "hidden")?.region).toMatch(/^\d+ hidden controls$/);
    expect(byLabel(obs, "More options")).toMatchObject({ role: "button", value: "collapsed", actions: ["click", "expand"] });
    expect(byLabel(obs, "Show panel")).toMatchObject({ value: "collapsed", actions: ["click", "expand"] });
  });

  test("T-EXT-06 off-screen elements are listed as not visible", async () => {
    const f = await h.open("structure.html");
    const obs = await f.observe();
    expect(byLabel(obs, "Far below")).toMatchObject({ visible: false, enabled: true });
    expect(byLabel(obs, "Shadow action")).toMatchObject({ visible: true });
  });

  test("T-EXT-07 an open modal dialog disables everything behind it", async () => {
    const f = await h.open("structure.html");
    let obs = await f.observe();
    const res = await f.act({ action: "click_element", target_id: f.id(obs, "Open dialog") });
    expect(res.result.status).toBe("succeeded");
    obs = res.observation!;
    const dialog = obs.elements.find((e) => e.role === "dialog")!;
    expect(dialog.label).toBe("Confirm");
    expect(byLabel(obs, "Confirm")!.id).toBe(dialog.id);
    const ok = obs.elements.find((e) => e.role === "button" && e.label === "Confirm")!;
    expect(ok).toMatchObject({ enabled: true, parent: dialog.id });
    expect(byLabel(obs, "Replace content")).toMatchObject({ enabled: false });
  });

  test("T-EXT-08 element IDs are stable across snapshots of the same document", async () => {
    const f = await h.open("structure.html");
    const a = await f.observe();
    const b = await f.observe();
    expect(b.snapshot_id).not.toBe(a.snapshot_id);
    expect(f.id(b, "Shadow action")).toBe(f.id(a, "Shadow action"));
  });
});

describe("tables and size", () => {
  test("T-EXT-09 tables are extracted with headers; long tables are truncated and flagged", async () => {
    const f = await h.open("table.html");
    const obs = await f.observe();
    assertSchema("page-observation", obs);
    const [big, small] = obs.content.tables;
    expect(big).toMatchObject({ id: "t1", caption: "Laptop prices", columns: ["Model", "Price (INR)", "Weight (kg)"], truncated: true });
    expect(big.rows).toHaveLength(20);
    expect(big.rows[0]).toEqual(["Model 1", "40500", "1.01"]);
    expect(small).toMatchObject({ columns: ["Plan", "Storage"], rows: [["Basic", "50 GB"], ["Pro", null]] });
    expect(obs.completeness.truncated).toBe(true);
  });

  test("T-EXT-10 element cap and byte cap are explicit; observation is far smaller than the DOM", async () => {
    const f = await h.open("table.html");
    await f.page.evaluate(() => {
      const div = document.createElement("div");
      for (let i = 0; i < 450; i++) div.insertAdjacentHTML("beforeend", `<button>Item ${i}</button>`);
      document.body.appendChild(div);
    });
    const obs = await f.observe();
    expect(obs.elements).toHaveLength(300);
    expect(obs.completeness.truncated).toBe(true);
    expect(obs.completeness.omitted).toContainEqual({ region: "elements 301-450 (use expand_region with offset 300)", reason: "size_cap" });
    const small = await f.observe({ max_bytes: 4000 });
    expect(JSON.stringify(small).length).toBeLessThanOrEqual(4000);
    expect(small.completeness.omitted?.some((o) => o.reason === "size_cap" && /byte cap/.test(o.region))).toBe(true);

    // Rendered DOM size, excluding the extension bundle the harness injected.
    const domBytes = (fx: typeof f) => fx.page.evaluate(() => {
      const clone = document.documentElement.cloneNode(true) as HTMLElement;
      clone.querySelectorAll("script").forEach((s) => { if (s.textContent?.includes("__raven")) s.remove(); });
      return clone.outerHTML.length;
    });
    let ratio = 0;
    for (const page of ["form.html", "table.html", "structure.html"]) {
      const fx = await h.open(page);
      const dom = await domBytes(fx);
      const size = JSON.stringify(await fx.observe()).length;
      // form.html is ~2 KB: the fixed signals block alone is ~5% of it, so only judge pages big enough for the ratio to mean something.
      if (dom > 3000) ratio = Math.max(ratio, size / dom);
      console.log(`${page}: rendered DOM ${dom} bytes, observation ${size} bytes (${((size / dom) * 100).toFixed(0)}%)`);
    }
    expect(ratio).toBeLessThan(1);
  });
});

describe("bms-like page", () => {
  test("T-WEB-19 name comes from inner text; fixed overlay is reported as a dialog", async () => {
    const obs = await (await h.open("bms-like.html")).observe();
    expect(byLabel(obs, "Book tickets")?.role).toBe("button");
    const overlay = obs.elements.find((e) => e.role === "dialog")!;
    expect(overlay).toBeTruthy();
    const twoD = byLabel(obs, "2D")!;
    expect(twoD).toMatchObject({ role: "button", enabled: true, parent: overlay.id }); // same field as role=dialog children (T-EXT-07)
  });
});
