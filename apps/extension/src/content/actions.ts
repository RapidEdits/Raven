/**
 * Executes one ActionRequest against the registry of the latest snapshot, then re-observes and
 * verifies. Never retries: a consequential action (submit, navigation) is attempted at most once.
 *
 * Status meanings (action-result.schema.json):
 *   succeeded  the intended state change was observed (value read back, state flipped, DOM changed)
 *   uncertain  the action was dispatched but no change could be confirmed
 *   stale      the snapshot or target is no longer current: observe again
 *   blocked    refused before acting (disabled, obscured, hidden, sensitive field)
 *   failed     invalid request, unsupported control, or an error while acting
 */

import type { ActionRequest, ActionResult, PageObservation } from "../../../../packages/contracts/src/index.ts";
import {
  clean,
  composedContains,
  currentFingerprint,
  inViewport,
  isRendered,
  isSubmitControl,
  LIMITS,
  observe,
  readTable,
  valueOf,
} from "./extract.ts";
import type { Entry, Registry } from "./registry.ts";

export interface ActResponse {
  result: ActionResult;
  observation?: PageObservation;
}

const ACTIONS = new Set([
  "observe_page", "expand_region", "navigate", "fill_element", "click_element", "select_option", "scroll_page",
  "extract_table",
]);
const ID_RE = /^[A-Za-z0-9_-]{1,64}$/;
const MAX_FILL = 8000;
const PAGE_LIMIT_MAX = 300;

function result(req: Pick<ActionRequest, "action_id">, status: ActionResult["status"], evidence: Record<string, unknown>,
  next: string | null, error: { code: string; message: string; retryable?: boolean } | null = null): ActionResult {
  return {
    action_id: ID_RE.test(req.action_id) ? req.action_id : "invalid",
    status,
    evidence,
    next_snapshot_id: next,
    error: error ? { code: error.code, message: error.message, retryable: error.retryable ?? false } : null,
  };
}

const fail = (req: ActionRequest, code: string, message: string, evidence: Record<string, unknown> = {}) =>
  ({ result: result(req, "failed", evidence, null, { code, message }) });
const block = (req: ActionRequest, code: string, message: string, evidence: Record<string, unknown> = {}) =>
  ({ result: result(req, "blocked", evidence, null, { code, message }) });
const stale = (req: ActionRequest, code: string, message: string, reg: Registry) =>
  ({ result: result(req, "stale", { current_snapshot_id: reg.snapshotId }, null, { code, message, retryable: true }) });

function describe(el: Element): string {
  const id = el.id ? `#${el.id}` : "";
  const cls = typeof el.className === "string" && el.className ? `.${el.className.trim().split(/\s+/)[0]}` : "";
  const text = clean(el.textContent, 40);
  return `${el.localName}${id}${cls}${text ? ` "${text}"` : ""}`;
}

function nativeSetter(el: Element, prop: "value"): ((v: string) => void) | undefined {
  const win = el.ownerDocument.defaultView ?? window;
  const proto = el.localName === "textarea" ? win.HTMLTextAreaElement.prototype
    : el.localName === "select" ? win.HTMLSelectElement.prototype : win.HTMLInputElement.prototype;
  return Object.getOwnPropertyDescriptor(proto, prop)?.set;
}

function fire(el: Element, type: string, init: Record<string, unknown> = {}) {
  const win = el.ownerDocument.defaultView ?? window;
  const base = { bubbles: true, cancelable: true, composed: true, ...init };
  let ev: Event;
  if (type.startsWith("pointer")) ev = new win.PointerEvent(type, { pointerId: 1, pointerType: "mouse", isPrimary: true, ...base });
  else if (type.startsWith("mouse") || type === "click") ev = new win.MouseEvent(type, base);
  else if (type === "input" || type === "beforeinput") ev = new win.InputEvent(type, base);
  else ev = new win.Event(type, base);
  return el.dispatchEvent(ev);
}

/** Resolve and validate a target from the current snapshot. Returns an Entry + element or a response. */
function resolve(reg: Registry, req: ActionRequest): { entry: Entry; el: Element } | ActResponse {
  const id = req.target_id ?? "";
  if (!/^e[0-9]+$/.test(id)) return fail(req, "bad_request", "target_id must be an element ID like e12.");
  const entry = reg.entries.get(id);
  if (!entry) return stale(req, "unknown_element", `${id} is not in the current snapshot.`, reg);
  const el = entry.ref.deref();
  if (!el || !el.isConnected) return stale(req, "element_detached", `${id} was removed from the page.`, reg);
  if ((entry.liveFingerprint ? entry.liveFingerprint(el) : currentFingerprint(el)) !== entry.fingerprint) {
    return stale(req, "element_changed", `${id} now has a different role or label; observe again.`, reg);
  }
  return { entry, el };
}

function preflight(req: ActionRequest, entry: Entry, el: Element, needed: "fill" | "click" | "select"): ActResponse | null {
  if (!entry.record.actions.includes(needed)) {
    return fail(req, "action_not_supported", `${entry.record.id} (${entry.record.role}) does not support ${needed}.`);
  }
  if (entry.sensitive) {
    return block(req, "sensitive_field", "Raven does not read or enter values in this sensitive field.");
  }
  if (!isRendered(el)) return block(req, "not_visible", `${entry.record.id} is not rendered.`);
  const live = observeEnabled(el);
  if (!live) return block(req, "disabled", `${entry.record.id} is disabled or behind a modal dialog.`);
  return null;
}

function observeEnabled(el: Element): boolean {
  if ((el as HTMLInputElement).matches?.(":disabled")) return false;
  if (el.closest("[aria-disabled='true']") || el.closest("[inert]")) return false;
  let modal: Element | null = null;
  try { modal = document.querySelector("dialog:modal"); } catch { /* unsupported */ }
  return !(modal && !composedContains(modal, el));
}

/** Scroll unless the element's centre point is on screen (a partly visible element can't be hit-tested). */
async function scrollIntoViewAndWait(el: Element) {
  const r = el.getBoundingClientRect();
  const win = el.ownerDocument.defaultView ?? window;
  const cx = r.left + r.width / 2;
  const cy = r.top + r.height / 2;
  const centreVisible = inViewport(el) && cx >= 0 && cy >= 0 && cx < win.innerWidth && cy < win.innerHeight;
  if (!centreVisible) {
    el.scrollIntoView({ block: "center", inline: "nearest" });
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  }
}

/** Topmost element at the centre of el, resolved through shadow roots. */
function hitTest(el: Element): Element | null {
  const r = el.getBoundingClientRect();
  const x = r.left + r.width / 2;
  const y = r.top + r.height / 2;
  let hit: Element | null = el.ownerDocument.elementFromPoint(x, y);
  while (hit?.shadowRoot) {
    const inner = hit.shadowRoot.elementFromPoint(x, y);
    if (!inner || inner === hit) break;
    hit = inner;
  }
  return hit;
}

function reachable(el: Element, hit: Element | null): boolean {
  if (!hit) return false;
  if (hit === el || composedContains(el, hit)) return true;
  const label = hit.closest("label") as HTMLLabelElement | null;
  if (label && label.control === el) return true;
  return false;
}

async function afterMutation(reg: Registry, req: ActionRequest, status: ActionResult["status"],
  evidence: Record<string, unknown>, mutationsBefore: number): Promise<ActResponse> {
  const settle = await reg.settle();
  evidence.dom_mutations = reg.mutations - mutationsBefore;
  evidence.settled = settle.settled;
  evidence.waited_ms = settle.waited_ms;
  const observation = observe(reg);
  return { result: result(req, status, evidence, observation.snapshot_id), observation };
}

// ---- actions ------------------------------------------------------------------------------------------

async function fillElement(reg: Registry, req: ActionRequest): Promise<ActResponse> {
  const raw = req.arguments.text ?? req.arguments.value;
  if (typeof raw !== "string") return fail(req, "bad_request", "fill_element needs arguments.text (string).");
  if (raw.length > MAX_FILL) return fail(req, "bad_request", `text longer than ${MAX_FILL} characters.`);
  const r = resolve(reg, req);
  if ("result" in r) return r;
  const { entry, el } = r;
  const pre = preflight(req, entry, el, "fill");
  if (pre) return pre;

  const before = reg.mutations;
  await scrollIntoViewAndWait(el);
  const doc = el.ownerDocument;
  const html = el as HTMLInputElement;
  (el as HTMLElement).focus();
  let method = "insertText";
  if (el.localName === "input" || el.localName === "textarea") {
    html.select?.();
    const ok = raw === "" ? doc.execCommand("delete") : doc.execCommand("insertText", false, raw);
    if (!ok || html.value !== raw) {
      // e.g. date/number inputs: set through the native setter so frameworks see the change, then fire input.
      method = "native_setter";
      nativeSetter(el, "value")?.call(el, raw);
      fire(el, "input", { inputType: "insertText", data: raw });
    }
    fire(el, "change");
  } else {
    const range = doc.createRange();
    range.selectNodeContents(el);
    const sel = doc.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(range);
    if (!doc.execCommand("insertText", false, raw)) {
      method = "text_content";
      el.textContent = raw;
      fire(el, "input", { inputType: "insertText", data: raw });
    }
  }
  const observed = valueOf(el, entry.record.role) ?? "";
  const matches = el.localName === "input" || el.localName === "textarea" ? html.value === raw : observed.trim() === raw.trim();
  return afterMutation(reg, req, matches ? "succeeded" : "uncertain", {
    target: entry.record.id, method, expected: raw, observed_value: observed, verified: matches,
  }, before);
}

/** The commit-word classifier, verbatim the service policy's (policy.py COMMIT_RE). */
export const COMMIT_WORDS = /\b(send|submit|book|pay|proceed|confirm|place order|buy|checkout)\b/i;

/** Commit controls (spec 3.3): a button, link or menu item labelled with a commit word, or a form submit control. */
export function isCommitControl(entry: Entry, el: Element): boolean {
  const { role, label } = entry.record;
  if ((role === "button" || role === "link" || role === "menuitem") && COMMIT_WORDS.test(label)) return true;
  if (entry.record.submit || isSubmitControl(el)) return true;
  const form = (el as HTMLButtonElement).form ?? null;
  const type = ((el as HTMLButtonElement).type || "").toLowerCase();
  return Boolean(form && (type === "submit" || type === "image"));
}

async function clickElement(reg: Registry, req: ActionRequest): Promise<ActResponse> {
  const r = resolve(reg, req);
  if ("result" in r) return r;
  const { entry, el } = r;
  const pre = preflight(req, entry, el, "click");
  if (pre) return pre;
  // Defence in depth: the service gates commit clicks behind the user's approval and marks approved requests.
  // Anything else that reaches the page (an older service, a bug, the popup) cannot commit.
  if (req.approved !== true && isCommitControl(entry, el)) {
    return block(req, "approval_required", `${entry.record.id} commits something (send, submit, book, pay); it needs the user's approval.`);
  }

  await scrollIntoViewAndWait(el);
  // Hit test at the element's centre. Only a DIFFERENT element on top counts as "covered". No element at all
  // means the point is outside the rendered viewport (minimized or hidden window): the check is impossible,
  // not failed, so the click goes ahead and the evidence says so.
  const hit = hitTest(el);
  const win0 = el.ownerDocument.defaultView ?? window;
  let hitTestNote: string | null = null;
  if (hit === null) {
    hitTestNote = `unavailable (no element at the target point; viewport ${win0.innerWidth}x${win0.innerHeight})`;
  } else if (!reachable(el, hit)) {
    return block(req, "obscured", `${entry.record.id} is covered by another element.`, { obscured_by: describe(hit) });
  }

  const role = entry.record.role;
  const stateBefore = valueOf(el, role) ?? null;
  const urlBefore = location.href;
  const form = (el as HTMLButtonElement).form ?? null;
  const type = ((el as HTMLButtonElement).type || "").toLowerCase();
  const consequential = Boolean(form && (type === "submit" || type === "image"));
  const anchor = el.closest("a[href]") as HTMLAnchorElement | null;
  const leavesDocument = Boolean(anchor && anchor.target !== "_blank" && !(anchor.getAttribute("href") ?? "").startsWith("#")
    && !sameDocument(anchor.href, urlBefore));
  const before = reg.mutations;

  const dispatch = () => {
    const r2 = el.getBoundingClientRect();
    const coords = { clientX: r2.left + r2.width / 2, clientY: r2.top + r2.height / 2, button: 0 };
    fire(el, "pointerover", coords);
    fire(el, "pointerdown", { ...coords, buttons: 1 });
    fire(el, "mousedown", { ...coords, buttons: 1 });
    (el as HTMLElement).focus?.();
    fire(el, "pointerup", coords);
    fire(el, "mouseup", coords);
    (el as HTMLElement).click(); // fires click and runs default actions (toggle, submit, follow link)
  };

  if (leavesDocument) {
    // This document (and this script) is about to unload: report now; the background verifies the new URL.
    setTimeout(dispatch, 0);
    return {
      result: result(req, "uncertain", {
        target: entry.record.id, navigation_expected: true, ...(hitTestNote ? { hit_test: hitTestNote } : {}), href: anchor!.href, consequential,
        note: "Page is navigating; verify with the tab URL and a new observation.",
      }, null),
    };
  }

  // A click can submit a form. If the page does not cancel the submission, the browser loads a NEW document
  // (Wikipedia's search does this): this document is about to unload, so reading it after a settle would hand
  // back a dead snapshot. Listen on the window in the bubble phase, i.e. after the page's own form handlers,
  // and check the event once dispatch() has returned (all handlers have run by then).
  const win = el.ownerDocument.defaultView ?? window;
  let submitted: SubmitEvent | null = null;
  const onSubmit = (ev: Event) => { submitted = ev as SubmitEvent; };
  win.addEventListener("submit", onSubmit);
  try {
    dispatch();
  } finally {
    win.removeEventListener("submit", onSubmit);
  }
  const sub = submitted as SubmitEvent | null;
  if (sub && !sub.defaultPrevented && (sub.target as Element | null)?.ownerDocument === document) {
    const f = sub.target as HTMLFormElement;
    const method = (sub.submitter?.getAttribute("formmethod") ?? f.getAttribute("method") ?? "get").toLowerCase();
    const target = (sub.submitter?.getAttribute("formtarget") ?? f.getAttribute("target") ?? "").toLowerCase();
    if (method !== "dialog" && target !== "_blank") {
      return {
        result: result(req, "uncertain", {
          target: entry.record.id, navigation_expected: true, ...(hitTestNote ? { hit_test: hitTestNote } : {}), href: f.action, consequential: true,
          note: "Form submitted; the page is loading a new document. Verify with the tab URL and a new observation.",
        }, null),
      };
    }
  }

  let settle = await reg.settle(500, 3000); // spec 3.6: quiet for 500 ms, up to 3 s
  const changed = () => {
    const after = el.isConnected ? valueOf(el, role) ?? null : null;
    return { after, ok: (stateBefore !== after && el.isConnected) || location.href !== urlBefore || reg.mutations - before > 0 };
  };
  // A click made while the page was still loading can be ignored (late-bound handlers). If nothing changed after
  // the settle (500 ms quiet already outlasts a late-binding page), click once more. Never for a form submit or
  // a commit control (form submit, or a commit-word label like Book/Pay/Confirm): that could double-commit.
  let retried = false;
  if (!changed().ok && el.isConnected && !consequential && !isSubmitControl(el) && !COMMIT_WORDS.test(entry.record.label)) {
    retried = true;
    dispatch();
    settle = await reg.settle();
  }
  const mutations = reg.mutations - before;
  const { after: stateAfter, ok: succeeded } = changed();
  const urlChanged = location.href !== urlBefore;
  const observation = observe(reg);
  return {
    result: result(req, succeeded ? "succeeded" : "uncertain", {
      target: entry.record.id, consequential, state_before: stateBefore, state_after: stateAfter, url_changed: urlChanged,
      ...(hitTestNote ? { hit_test: hitTestNote } : {}),
      dom_mutations: mutations, settled: settle.settled, waited_ms: settle.waited_ms,
      ...(retried ? { retried: true } : {}),
      ...(succeeded ? {} : { note: "Click dispatched but no change was observed." }),
    }, observation.snapshot_id),
    observation,
  };
}

function sameDocument(href: string, current: string): boolean {
  try {
    const a = new URL(href, current);
    const b = new URL(current);
    if (a.protocol === "javascript:") return true;
    a.hash = "";
    b.hash = "";
    return a.href === b.href && new URL(href, current).hash !== "";
  } catch {
    return false;
  }
}

async function selectOption(reg: Registry, req: ActionRequest): Promise<ActResponse> {
  const wanted = req.arguments.option ?? req.arguments.value;
  if (typeof wanted !== "string") return fail(req, "bad_request", "select_option needs arguments.option (string).");
  const r = resolve(reg, req);
  if ("result" in r) return r;
  const { entry, el } = r;
  if (el.localName !== "select") {
    return fail(req, "unsupported_control", `${entry.record.id} is a custom ${entry.record.role}; open it with click_element and choose an option.`);
  }
  const pre = preflight(req, entry, el, "select");
  if (pre) return pre;
  const select = el as HTMLSelectElement;
  const opts = Array.from(select.options).filter((o) => !o.disabled);
  const norm = (s: string) => clean(s).toLowerCase();
  const w = norm(wanted);
  let opt = opts.find((o) => o.value === wanted) ?? opts.find((o) => norm(o.text) === w);
  if (!opt) {
    const partial = opts.filter((o) => norm(o.text).includes(w));
    if (partial.length === 1) opt = partial[0];
    else {
      return fail(req, "option_not_found", partial.length > 1 ? `"${wanted}" matches several options.` : `No option "${wanted}".`, {
        options: opts.slice(0, 50).map((o) => clean(o.text)),
      });
    }
  }
  const before = reg.mutations;
  await scrollIntoViewAndWait(el);
  select.focus();
  nativeSetter(el, "value")?.call(el, opt.value);
  fire(el, "input");
  fire(el, "change");
  const verified = select.value === opt.value;
  return afterMutation(reg, req, verified ? "succeeded" : "uncertain", {
    target: entry.record.id, selected: clean(opt.text), value: opt.value, verified,
  }, before);
}

async function scrollPage(reg: Registry, req: ActionRequest): Promise<ActResponse> {
  const dir = req.arguments.direction ?? "down";
  if (dir !== "down" && dir !== "up") return fail(req, "bad_request", "direction must be 'up' or 'down'.");
  let scroller: Element | null = null;
  if (req.target_id) {
    const r = resolve(reg, req);
    if ("result" in r) return r;
    scroller = r.el;
  }
  const win = window;
  const amountArg = req.arguments.amount;
  // A minimized or hidden window reports a (near) zero viewport height: use a fixed screenful instead.
  const page = scroller ? scroller.clientHeight || 400 : win.innerHeight >= 100 ? win.innerHeight : 800;
  const amount = typeof amountArg === "number" ? Math.max(1, Math.min(amountArg, 100_000)) : Math.round(page * 0.85);
  const pos = () => (scroller ? scroller.scrollTop : win.scrollY);
  const before = pos();
  const elementsBefore = reg.order.length;
  const mutBefore = reg.mutations;
  (scroller ?? win).scrollBy({ top: dir === "down" ? amount : -amount, behavior: "instant" as ScrollBehavior });
  const settle = await reg.settle(300, 2500); // lazy loaders usually react within this window
  const after = pos();
  const observation = observe(reg);
  const moved = Math.round(after - before);
  const docEl = document.documentElement;
  const atEnd = scroller
    ? scroller.scrollTop + scroller.clientHeight >= scroller.scrollHeight - 2
    : win.scrollY + win.innerHeight >= docEl.scrollHeight - 2;
  return {
    result: result(req, moved !== 0 ? "succeeded" : "uncertain", {
      moved_px: moved, scroll_position: Math.round(after), at_end: dir === "down" ? atEnd : after <= 0,
      dom_mutations: reg.mutations - mutBefore, new_elements: reg.order.length - elementsBefore,
      settled: settle.settled, ...(moved === 0 ? { note: "Already at the end; nothing scrolled." } : {}),
    }, observation.snapshot_id),
    observation,
  };
}

function expandRegion(reg: Registry, req: ActionRequest): ActResponse {
  const offset = Number(req.arguments.offset ?? 0);
  const limit = Math.min(Number(req.arguments.limit ?? LIMITS.maxElements), PAGE_LIMIT_MAX);
  if (!Number.isInteger(offset) || offset < 0 || !Number.isInteger(limit) || limit < 1) {
    return fail(req, "bad_request", "offset must be >= 0 and limit >= 1.");
  }
  let ids = reg.order;
  if (req.target_id) {
    const r = resolve(reg, req);
    if ("result" in r) return r;
    const root = r.el;
    ids = ids.filter((id) => {
      if (id === req.target_id) return false;
      const el = reg.entries.get(id)?.ref.deref();
      return Boolean(el && composedContains(root, el));
    });
  }
  const page = ids.slice(offset, offset + limit).map((id) => reg.entries.get(id)!.record);
  const next = offset + limit < ids.length ? offset + limit : null;
  return {
    result: result(req, "succeeded", { region: req.target_id ?? "page", elements: page, offset, total: ids.length, next_offset: next },
      reg.snapshotId),
  };
}

function extractTable(reg: Registry, req: ActionRequest): ActResponse {
  const id = req.target_id ?? "";
  if (!/^t[0-9]+$/.test(id)) return fail(req, "bad_request", "target_id must be a table ID like t1.");
  const table = reg.tables.get(id)?.deref();
  if (!table) return stale(req, "unknown_table", `${id} is not in the current snapshot.`, reg);
  if (!table.isConnected) return stale(req, "element_detached", `${id} was removed from the page.`, reg);
  const offset = Number(req.arguments.offset ?? 0);
  const limit = Math.min(Number(req.arguments.limit ?? 100), 500);
  if (!Number.isInteger(offset) || offset < 0 || !Number.isInteger(limit) || limit < 1) {
    return fail(req, "bad_request", "offset must be >= 0 and limit >= 1.");
  }
  const data = readTable(table);
  const next = offset + limit < data.rows.length ? offset + limit : null;
  return {
    result: result(req, "succeeded", {
      table: id, caption: data.caption, columns: data.columns, rows: data.rows.slice(offset, offset + limit),
      offset, total_rows: data.rows.length, next_offset: next,
    }, reg.snapshotId),
  };
}

export async function act(reg: Registry, req: ActionRequest): Promise<ActResponse> {
  if (!req || typeof req !== "object" || !ACTIONS.has(req.action) || !ID_RE.test(req.action_id ?? "")) {
    return { result: result({ action_id: String(req?.action_id ?? "invalid") }, "failed", {}, null,
      { code: "bad_request", message: "Invalid action request." }) };
  }
  if (typeof req.arguments !== "object" || req.arguments === null) req = { ...req, arguments: {} };
  if (req.action === "observe_page") {
    const observation = observe(reg, req.arguments as { max_elements?: number });
    return { result: result(req, "succeeded", { elements: observation.elements.length }, observation.snapshot_id), observation };
  }
  if (req.action === "navigate") {
    return fail(req, "background_only", "navigate is performed by the extension background, not the page.");
  }
  // Every other action must reference the latest observation of this document.
  if (!reg.snapshotId || req.snapshot_id !== reg.snapshotId) {
    return stale(req, "snapshot_superseded", `Snapshot ${req.snapshot_id} is not current; observe again.`, reg);
  }
  try {
    switch (req.action) {
      case "fill_element": return await fillElement(reg, req);
      case "click_element": return await clickElement(reg, req);
      case "select_option": return await selectOption(reg, req);
      case "scroll_page": return await scrollPage(reg, req);
      case "expand_region": return expandRegion(reg, req);
      case "extract_table": return extractTable(reg, req);
    }
  } catch (exc) {
    return fail(req, "action_error", `${(exc as Error)?.name ?? "Error"}: ${clean((exc as Error)?.message, 200)}`);
  }
  return fail(req, "bad_request", "Unhandled action.");
}

