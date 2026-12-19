/** Developer popup: observe the active tab and run single action requests by hand (milestone 2 manual check). */

import type { PageObservation } from "../../../packages/contracts/src/index.ts";

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const output = $<HTMLPreElement>("output");
const summary = $<HTMLDivElement>("summary");
const request = $<HTMLTextAreaElement>("request");

let counter = 0;

function show(value: unknown, note: string, isError = false) {
  output.textContent = JSON.stringify(value, null, 2);
  summary.textContent = note;
  summary.className = isError ? "error" : "";
}

function template(obs: PageObservation) {
  const target = obs.elements.find((e) => e.actions.includes("fill")) ?? obs.elements[0];
  request.value = JSON.stringify({
    task_id: "manual",
    action_id: `a${++counter}`,
    snapshot_id: obs.snapshot_id,
    tab_id: obs.tab_id,
    action: target?.actions.includes("fill") ? "fill_element" : "click_element",
    target_id: target?.id ?? null,
    arguments: target?.actions.includes("fill") ? { text: "hello" } : {},
  }, null, 2);
}

function remember(obs: PageObservation | undefined) {
  if (!obs) return;

  template(obs);
}

$("observe").addEventListener("click", async () => {
  summary.textContent = "Observing…";
  const res = await chrome.runtime.sendMessage({ op: "observe-active" });
  if (res?.error) return show(res, res.error, true);
  const obs = res.observation as PageObservation;
  remember(obs);
  const bytes = JSON.stringify(obs).length;
  const omitted = obs.completeness.omitted?.length ?? 0;
  show(obs, `${obs.elements.length} elements · ${obs.content.tables.length} tables · ${bytes.toLocaleString()} bytes` +
    `${obs.completeness.truncated ? " · truncated" : ""}${omitted ? ` · ${omitted} omissions` : ""}`);
});

async function refreshLink() {
  const el = $<HTMLDivElement>("link");
  const s = await chrome.runtime.sendMessage({ op: "link-status" });
  if (s?.service) { el.textContent = "Connected to the Raven service."; el.className = "ok"; }
  else if (s?.host) { el.textContent = "Native host running; Raven service not reachable (is it started?)."; el.className = "warn"; }
  else { el.textContent = "Not connected: run scripts/install-native-host.ps1, then reload this extension."; el.className = "warn"; }
  const all = await chrome.permissions.contains({ origins: ["https://*/*", "http://*/*"] });
  $<HTMLDivElement>("grant-row").hidden = all;
}
void refreshLink();

$("grant").addEventListener("click", async () => {
  // Optional, user-granted: lets Raven read pages beyond the built-in list (Wikipedia, localhost).
  const granted = await chrome.permissions.request({ origins: ["https://*/*", "http://*/*"] });
  summary.textContent = granted ? "Raven may now read any http(s) page it opens." : "Not granted.";
  void refreshLink();
});

$("grant-site").addEventListener("click", async () => {
  // Per-site grant: asks Chrome for just the active tab's origin (must run from this click).
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  let origin: string;
  try { origin = new URL(tab?.url ?? "").origin; } catch { summary.textContent = "Not granted: this tab has no web address."; return; }
  if (!/^https?:/.test(origin)) { summary.textContent = "Not granted: only http(s) sites can be granted."; return; }
  const granted = await chrome.permissions.request({ origins: [`${origin}/*`] });
  summary.textContent = granted ? `Granted: ${origin}` : `Not granted: ${origin}`;
  void refreshLink();
});

$("copy").addEventListener("click", async () => {
  await navigator.clipboard.writeText(output.textContent ?? "");
  summary.textContent = "Copied.";
});

$("run").addEventListener("click", async () => {
  let req: unknown;
  try { req = JSON.parse(request.value); } catch { return show({}, "Request is not valid JSON.", true); }
  summary.textContent = "Running…";
  const res = await chrome.runtime.sendMessage({ op: "act-active", request: req });
  if (res?.error && !res.result) return show(res, String(res.error), true);
  remember(res.observation);
  show(res.result, `Result: ${res.result.status}${res.result.error ? ` (${res.result.error.code})` : ""}` +
    `${res.observation ? " · new snapshot loaded into the request box" : ""}`, res.result.status === "failed");
});


