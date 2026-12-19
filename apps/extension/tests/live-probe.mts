/**
 * Diagnostic (not part of the test suite): load a live page in headless Chrome at width W, inject the built
 * content bundle, list elements whose label matches a pattern, and try clicking each clickable one, printing
 * what the hit test saw. Example:
 *   W=1000 npx tsx tests/live-probe.mts https://en.wikipedia.org search
 */
import { readFile } from "node:fs/promises";
import { chromium } from "playwright-core";

const [url, pattern] = process.argv.slice(2);
const re = new RegExp(pattern, "i");
const bundle = await readFile(new URL("../dist/content.js", import.meta.url), "utf8");
const browser = await chromium.launch({ channel: "chrome", headless: true });
const page = await browser.newPage({ viewport: { width: Number(process.env.W ?? 1280), height: 800 } });
await page.goto(url, { waitUntil: "load" });
await page.addScriptTag({ content: bundle });
const call = (m: object) => page.evaluate((x) => (globalThis as any).__raven.handle(x), m) as Promise<any>;
let obs = await call({ type: "raven", op: "observe", options: { tab_id: "1" } });
const matching = () => obs.elements.filter((e: any) => re.test(e.label));
for (const e of matching()) console.log(`  ${e.id} ${e.role} "${e.label}" visible=${e.visible} enabled=${e.enabled} ${JSON.stringify(e.actions)} value=${e.value ?? ""}`);
for (const e of matching().filter((x: any) => x.actions.includes("click"))) {
  const r = await call({ type: "raven", op: "act", request: { task_id: "p", action_id: `a${e.id}`, snapshot_id: obs.snapshot_id,
    tab_id: "1", action: "click_element", target_id: e.id, arguments: {} } });
  console.log(`click ${e.id} "${e.label}": ${r.result.status} ${r.result.error?.code ?? ""} ${JSON.stringify(r.result.evidence).slice(0, 300)}`);
  if (r.observation) {
    obs = r.observation;
    const now = matching().map((x: any) => `${x.id} ${x.role} "${x.label}" visible=${x.visible}`);
    console.log("   after:", now.join(" | "));
  }
  if (r.result.status === "succeeded") break;
}
await browser.close();
