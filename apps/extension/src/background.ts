/**
 * MV3 service worker. Owns tab-level work the page cannot do: opening Raven's own tabs, injecting the
 * content script, tracking document generations, performing `navigate`, verifying clicks that left the
 * document, and the native-messaging link to the Raven service.
 *
 * Link: chrome.runtime.connectNative("com.raven.host") → native host → authenticated WebSocket → service.
 * Requests from the service: { type:"request", id, method, params } → { type:"response", id, ok, result|error }.
 * Methods: open_tab, observe, act, close_tab, tab_info.
 *
 * Tab ownership: the service may only observe or act in tabs Raven opened through open_tab. The user's other
 * tabs are never touched by the agent (the popup can still observe the active tab for manual checks).
 */

import type { ActionRequest, ActionResult, PageObservation } from "../../../packages/contracts/src/index.ts";
import { isSameDocumentNavigation } from "./nav.ts";

type ActResponse = { result: ActionResult; observation?: PageObservation };
type ObserveOpts = { max_elements?: number; max_bytes?: number };

const VERSION = chrome.runtime.getManifest().version;
const generations = new Map<number, number>();
const owned = new Set<number>(); // tabs opened by Raven for the agent

chrome.webNavigation.onCommitted.addListener((d) => {
  if (d.frameId === 0) generations.set(d.tabId, (generations.get(d.tabId) ?? 0) + 1);
});

// Top-frame document loads per tab, from the browser's own events. Used to notice that an action caused a
// navigation even when the page could not tell (script-driven submit or location change) and to wait for it
// without the race of listening only after it may already have finished.
const navStarted = new Map<number, number>();
const navFinished = new Map<number, number>();
chrome.webNavigation.onBeforeNavigate.addListener((d) => {
  if (d.frameId === 0) navStarted.set(d.tabId, d.timeStamp);
});
const finished = (d: { tabId: number; frameId: number; timeStamp: number }) => {
  if (d.frameId === 0) navFinished.set(d.tabId, d.timeStamp);
};
chrome.webNavigation.onCompleted.addListener(finished);
chrome.webNavigation.onErrorOccurred.addListener(finished);

const navigationSince = (tabId: number, since: number) => (navStarted.get(tabId) ?? 0) >= since;

/** Wait until a top-frame navigation that started at/after `since` has finished (loaded or failed). */
async function waitForNavigation(tabId: number, since: number, timeoutMs = 15_000): Promise<boolean> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const started = navStarted.get(tabId) ?? 0;
    if (started >= since && (navFinished.get(tabId) ?? 0) >= started) return true;
    await new Promise((r) => setTimeout(r, 100));
  }
  return false;
}
chrome.tabs.onRemoved.addListener((tabId) => {
  generations.delete(tabId);
  owned.delete(tabId);
  void chrome.storage.session.set({ owned: [...owned] });
});
// A service worker can restart; keep ownership across restarts within the browser session.
const ready = chrome.storage.session.get("owned").then((v) => {
  for (const id of (v.owned as number[] | undefined) ?? []) owned.add(id);
});

const err = (action_id: string, status: ActionResult["status"], code: string, message: string,
  evidence: Record<string, unknown> = {}): ActResponse => ({
  result: { action_id, status, evidence, next_snapshot_id: null, error: { code, message, retryable: status === "stale" } },
});

async function inject(tabId: number): Promise<void> {
  await chrome.scripting.executeScript({ target: { tabId, frameIds: [0] }, files: ["content.js"] });
}

function context(tabId: number) {
  return { tab_id: String(tabId), frame_id: "0", document_generation: generations.get(tabId) ?? 0 };
}

async function send<T>(tabId: number, msg: object, options: ObserveOpts = {}): Promise<T> {
  await inject(tabId); // idempotent: the script guards against double initialisation
  return chrome.tabs.sendMessage(tabId, { type: "raven", ...msg, options: { ...context(tabId), ...options } }, { frameId: 0 }) as Promise<T>;
}

export async function observeTab(tabId: number, options: ObserveOpts = {}): Promise<PageObservation> {
  return send<PageObservation>(tabId, { op: "observe" }, options);
}

function httpUrl(raw: unknown): URL | null {
  try {
    const u = new URL(String(raw));
    return u.protocol === "https:" || u.protocol === "http:" ? u : null;
  } catch {
    return null;
  }
}

export async function runAction(tabId: number, req: ActionRequest, observe: ObserveOpts = {}): Promise<ActResponse> {
  if (String(tabId) !== req.tab_id) return err(req.action_id, "blocked", "tab_mismatch", "Request targets a different tab.");

  if (req.action === "navigate") {
    const parsed = httpUrl(req.arguments?.url);
    if (!parsed) return err(req.action_id, "blocked", "scheme_not_allowed", "Only absolute http and https URLs can be opened.");
    const current = await chrome.tabs.get(tabId);
    if (isSameDocumentNavigation(current.url, parsed.href)) {
      // Only the #fragment changes: the page scrolls, no load happens. Observe the same document.
      await chrome.tabs.update(tabId, { url: parsed.href });
      await new Promise((r) => setTimeout(r, 300));
      const observation = await observeTab(tabId, observe);
      return { result: { action_id: req.action_id, status: "succeeded", evidence: { url: observation.url, same_document: true },
        next_snapshot_id: observation.snapshot_id, error: null }, observation };
    }
    const since = Date.now();
    await chrome.tabs.update(tabId, { url: parsed.href });
    if (!(await waitForNavigation(tabId, since, 20_000))) {
      return err(req.action_id, "uncertain", "load_timeout", "The page did not finish loading in time.");
    }
    const tab = await chrome.tabs.get(tabId);
    try {
      const observation = await observeTab(tabId, observe);
      return { result: { action_id: req.action_id, status: "succeeded", evidence: { url: observation.url }, next_snapshot_id: observation.snapshot_id, error: null }, observation };
    } catch (e) {
      return err(req.action_id, "uncertain", "observe_failed",
        `Navigated, but Raven has no permission to read this site: ${String(e)}`, { url: tab.url ?? null });
    }
  }

  const genBefore = generations.get(tabId) ?? 0;
  const started = Date.now();
  let response: ActResponse;
  try {
    response = await send<ActResponse>(tabId, { op: "act", request: req, observe });
  } catch (e) {
    // The document went away mid-action (a submit or script navigation): the reply channel died with it.
    response = err(req.action_id, "uncertain", "document_unloaded", "The page navigated during the action.", { error: String(e) });
    response.result.evidence.navigation_expected = true;
  }
  const mutating = req.action === "click_element" || req.action === "fill_element" || req.action === "select_option";
  if (mutating && !response.result.evidence?.navigation_expected) {
    // The page saw no navigation coming, but the browser may have started one (script-driven). Give it a moment.
    if (!navigationSince(tabId, started) && req.action === "click_element") await new Promise((r) => setTimeout(r, 250));
    if (navigationSince(tabId, started)) {
      response.result.evidence = { ...response.result.evidence, navigation_expected: true, navigation_seen_by: "browser" };
      response.observation = undefined; // it describes the document that just unloaded
    }
  }
  if (response.result.evidence?.navigation_expected) {
    const loaded = await waitForNavigation(tabId, started);
    const navigated = (generations.get(tabId) ?? 0) > genBefore;
    const observation = loaded ? await observeTab(tabId, observe).catch(() => undefined) : undefined;
    response.result = {
      ...response.result,
      status: navigated && observation ? "succeeded" : "uncertain",
      error: navigated && observation ? null : response.result.error,
      evidence: { ...response.result.evidence, navigated, url_after: observation?.url ?? null,
        ...(loaded ? {} : { note: "The new page did not finish loading in time." }) },
      next_snapshot_id: observation?.snapshot_id ?? null,
    };
    response.observation = observation;
  }
  return response;
}

// ---- service requests (native messaging) ----------------------------------------------------------------

class RpcError extends Error {
  constructor(public code: string, message: string) { super(message); }
}

function ownedTab(params: Record<string, unknown>): number {
  const id = Number(params.tab_id);
  if (!Number.isInteger(id) || !owned.has(id)) throw new RpcError("tab_not_owned", "Raven may only use tabs it opened for this task.");
  return id;
}

async function handleRequest(method: string, params: Record<string, unknown>): Promise<unknown> {
  await ready;
  const observe = (params.observe ?? {}) as ObserveOpts;
  switch (method) {
    case "open_tab": {
      const url = httpUrl(params.url);
      if (!url) throw new RpcError("scheme_not_allowed", "Only absolute http and https URLs can be opened.");
      const since = Date.now();
      const tab = await chrome.tabs.create({ url: url.href, active: true });
      if (tab.id === undefined) throw new RpcError("tab_failed", "Chrome did not create a tab.");
      owned.add(tab.id);
      await chrome.storage.session.set({ owned: [...owned] });
      if (!(await waitForNavigation(tab.id, since, 20_000))) throw new RpcError("load_timeout", "The page did not finish loading in time.");
      const observation = await observeTab(tab.id, observe).catch(() => undefined);
      const granted = observation ? undefined : await chrome.permissions.contains({ origins: [`${url.origin}/*`] });
      return { tab_id: String(tab.id), observation: observation ?? null, ...(granted === false ? { granted: false } : {}) };
    }
    case "observe":
      return observeTab(ownedTab(params), (params.options ?? observe) as ObserveOpts);
    case "gmail_read":
      return send<unknown>(ownedTab(params), { op: "gmail_read" });
    case "act": {
      const tabId = ownedTab(params);
      const res = await runAction(tabId, params.request as ActionRequest, observe);
      const navUrl = httpUrl((params.request as ActionRequest).arguments?.url);
      if ((params.request as ActionRequest).action === "navigate" && navUrl && !res.observation &&
          !(await chrome.permissions.contains({ origins: [`${navUrl.origin}/*`] }))) return { ...res, granted: false };
      return res;
    }
    case "close_tab": {
      const tabId = ownedTab(params);
      await chrome.tabs.remove(tabId);
      return { closed: true };
    }
    case "focus_tab": {
      const tabId = ownedTab(params);
      const tab = await chrome.tabs.update(tabId, { active: true });
      if (tab?.windowId !== undefined) {
        const win = await chrome.windows.get(tab.windowId);
        await chrome.windows.update(tab.windowId, win.state === "minimized" ? { focused: true, state: "normal" } : { focused: true });
      }
      return { focused: true };
    }
    case "tab_info": {
      const tab = await chrome.tabs.get(ownedTab(params));
      return { tab_id: String(tab.id), url: tab.url ?? null, title: tab.title ?? null, status: tab.status ?? null };
    }
    default:
      throw new RpcError("bad_method", `Unknown method ${method}.`);
  }
}

let port: chrome.runtime.Port | null = null;
let serviceLinked = false;
let reconnectDelay = 1000;

function connectHost() {
  try {
    port = chrome.runtime.connectNative("com.raven.host");
  } catch {
    port = null;
    setTimeout(connectHost, reconnectDelay);
    return;
  }
  port.onMessage.addListener((msg: { type?: string; id?: string; method?: string; params?: Record<string, unknown>; service?: string }) => {
    if (msg?.type === "status") {
      serviceLinked = msg.service === "connected";
      if (serviceLinked) reconnectDelay = 1000;
      return;
    }
    if (msg?.type !== "request" || typeof msg.id !== "string" || typeof msg.method !== "string") return;
    const id = msg.id;
    handleRequest(msg.method, msg.params ?? {}).then(
      (result) => port?.postMessage({ type: "response", id, ok: true, result }),
      (e) => port?.postMessage({ type: "response", id, ok: false,
        error: { code: e instanceof RpcError ? e.code : "browser_error", message: String(e?.message ?? e).slice(0, 500) } }),
    );
  });
  port.onDisconnect.addListener(() => {
    // Host missing (not installed) or exited. Retry with backoff; the popup shows the state.
    const reason = chrome.runtime.lastError?.message;
    if (reason) console.warn("Raven host disconnected:", reason);
    port = null;
    serviceLinked = false;
    setTimeout(connectHost, reconnectDelay);
    reconnectDelay = Math.min(reconnectDelay * 2, 30_000);
  });
  port.postMessage({ type: "hello", extension_id: chrome.runtime.id, extension_version: VERSION, user_agent: navigator.userAgent });
}
connectHost();

// ---- popup (developer view) -------------------------------------------------------------------------------

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  // Popup only (an extension page has no sender.tab). Content scripts never drive the background.
  if (sender.id !== chrome.runtime.id || sender.tab) return false;
  (async () => {
    if (msg?.op === "link-status") return { host: port !== null, service: serviceLinked, owned: [...owned] };
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab?.id) throw new Error("No active tab.");
    if (msg?.op === "observe-active") return { tabId: tab.id, observation: await observeTab(tab.id) };
    if (msg?.op === "act-active") return runAction(tab.id, { ...(msg.request as ActionRequest), tab_id: String(tab.id) });
    throw new Error("Unknown op.");
  })().then(sendResponse, (e) => sendResponse({ error: String(e?.message ?? e) }));
  return true;
});
