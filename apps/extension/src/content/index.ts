/**
 * Content-script entry. Injected on demand by the background (chrome.scripting.executeScript), once per
 * document. One Registry per document: a navigation creates a new document, a new script instance and an
 * empty registry, so element IDs from the old page can never resolve.
 *
 * Messages: { type: "raven", op: "observe", options } -> PageObservation
 *           { type: "raven", op: "act", request: ActionRequest } -> { result, observation? }
 *           { type: "raven", op: "ping" } -> { ok, snapshot_id, generation }
 *
 * Tests inject the same bundle into fixture pages and call globalThis.__raven.handle(message).
 */

import { act } from "./actions.ts";
import { observe } from "./extract.ts";
import { gmailRead } from "./gmail.ts";
import { Registry } from "./registry.ts";

interface Msg {
  type: "raven";
  op: "observe" | "act" | "ping" | "gmail_read";
  options?: { tab_id?: string; frame_id?: string; document_generation?: number; max_elements?: number; max_bytes?: number };
  /** Limits for observations taken after an act (e.g. smaller for the model). */
  observe?: { max_elements?: number; max_bytes?: number };
  request?: unknown;
}

const g = globalThis as typeof globalThis & { __raven?: { handle: (m: Msg) => Promise<unknown>; version: string } };

if (!g.__raven) {
  const reg = new Registry();

  const applyContext = (o: Msg["options"]) => {
    if (!o) return;
    if (typeof o.tab_id === "string") reg.tabId = o.tab_id;
    if (typeof o.frame_id === "string") reg.frameId = o.frame_id;
    if (Number.isInteger(o.document_generation) && o.document_generation! >= 0) reg.generation = o.document_generation!;
  };

  const handle = async (m: Msg): Promise<unknown> => {
    if (!m || m.type !== "raven") return { error: { code: "bad_request", message: "Not a Raven message.", retryable: false } };
    applyContext(m.options);
    switch (m.op) {
      case "ping":
        return { ok: true, snapshot_id: reg.snapshotId, generation: reg.generation };
      case "observe":
        return observe(reg, m.options ?? {});
      case "gmail_read":
        return gmailRead(document, reg);
      case "act":
        if (m.observe) reg.observeDefaults = { max_elements: m.observe.max_elements, max_bytes: m.observe.max_bytes };
        return act(reg, m.request as Parameters<typeof act>[1]);
      default:
        return { error: { code: "bad_request", message: "Unknown op.", retryable: false } };
    }
  };

  g.__raven = { handle, version: "0.1.0" };

  const runtime = (globalThis as { chrome?: typeof chrome }).chrome?.runtime;
  if (runtime?.id && runtime.onMessage) {
    runtime.onMessage.addListener((message, sender, sendResponse) => {
      // Only accept messages from this extension (background / popup), never from web pages.
      if (sender.id !== runtime.id || (message as Msg)?.type !== "raven") return false;
      handle(message as Msg).then(sendResponse, (e) =>
        sendResponse({ error: { code: "content_error", message: String(e?.message ?? e), retryable: false } }));
      return true; // async response
    });
  }
}
