/**
 * Builds a PageObservation from the live rendered DOM. Browser code does the extraction; the model
 * never invents page structure.
 *
 * Covered: interactive controls with accessible names, roles, values (when permitted), enabled/visible
 * state and allowed actions; forms and dialogs as parents; headings, readable text and tables; open
 * shadow roots (closed ones too when chrome.dom is available); same-origin iframes.
 * Filtered: script/style/template/noscript, input[type=hidden], unrendered nodes, sensitive values.
 * Reported (completeness.omitted): size caps, cross-origin frames, canvas, virtualised lists, hidden
 * controls, sensitive fields.
 */

import type {
  ElementAction,
  ObservedElement,
  OmissionReason,
  PageObservation,
} from "../../../../packages/contracts/src/index.ts";
import { Registry } from "./registry.ts";
import { detectSignals, isBookingContactField } from "./signals.ts";

export interface ObserveOptions {
  max_elements?: number;
  max_bytes?: number;
}

export const LIMITS = {
  maxElements: 300, // emitted per observation; the rest are reachable with expand_region
  registryCap: 5000, // nodes registered per snapshot
  maxBytes: 200_000, // serialized observation
  label: 500,
  value: 2000,
  textItem: 300,
  textTotal: 6000,
  headings: 100,
  tableRowsInObservation: 20,
  tableCell: 200,
  tables: 20,
};

const SKIP = new Set(["script", "style", "noscript", "template", "head", "meta", "link", "svg", "math"]);

const WIDGET_ROLES = new Set([
  "button", "link", "checkbox", "radio", "switch", "tab", "menuitem", "menuitemcheckbox", "menuitemradio",
  "option", "combobox", "textbox", "searchbox", "slider", "spinbutton", "listbox", "treeitem",
]);
const CLICK_ROLES = new Set([
  "button", "link", "checkbox", "radio", "switch", "tab", "menuitem", "menuitemcheckbox", "menuitemradio",
  "option", "treeitem",
]);
const FILL_ROLES = new Set(["textbox", "searchbox", "spinbutton"]);

const SENSITIVE_AUTOCOMPLETE = new Set([
  "current-password", "new-password", "one-time-code", "cc-number", "cc-csc", "cc-exp", "cc-exp-month",
  "cc-exp-year",
]);
const SENSITIVE_NAME = /(pass(word|wd)?|pwd|cvv|cvc|otp|ssn|card.?num|\bpin\b)/i;

export const clean = (s: string | null | undefined, max = LIMITS.label): string =>
  (s ?? "").replace(/\s+/g, " ").trim().slice(0, max);

// ---- rendering and geometry -------------------------------------------------------------------

export function isRendered(el: Element): boolean {
  if (!el.isConnected) return false;
  const anyEl = el as Element & { checkVisibility?: (o?: object) => boolean };
  if (anyEl.checkVisibility && !anyEl.checkVisibility({ visibilityProperty: true, checkVisibilityCSS: true })) {
    return false;
  }
  return el.getClientRects().length > 0;
}

export function inViewport(el: Element): boolean {
  const r = el.getBoundingClientRect();
  const win = el.ownerDocument.defaultView ?? window;
  return r.bottom > 0 && r.right > 0 && r.top < win.innerHeight && r.left < win.innerWidth;
}

/** Parent across shadow boundaries (shadow root → host). */
export function composedParent(n: Node): Node | null {
  if (n.parentNode instanceof ShadowRoot || (n.parentNode && n.parentNode.nodeType === 11)) {
    return (n.parentNode as ShadowRoot).host;
  }
  return n.parentNode;
}

export function composedContains(root: Node, n: Node | null): boolean {
  for (let cur: Node | null = n; cur; cur = composedParent(cur)) if (cur === root) return true;
  return false;
}

function shadowOf(el: Element): ShadowRoot | null {
  if (el.shadowRoot) return el.shadowRoot;
  // chrome.dom exists only in an extension content script; tests inject into the page's main world.
  const dom = (globalThis as unknown as { chrome?: { dom?: { openOrClosedShadowRoot?: (e: Element) => ShadowRoot | null } } })
    .chrome?.dom;
  try {
    return dom?.openOrClosedShadowRoot?.(el) ?? null;
  } catch {
    return null;
  }
}

// ---- semantics -----------------------------------------------------------------------------------

export function roleOf(el: Element): string | null {
  const explicit = el.getAttribute("role")?.trim().split(/\s+/)[0];
  if (explicit && WIDGET_ROLES.has(explicit)) return explicit;
  const tag = el.localName;
  if (tag === "a") return el.hasAttribute("href") ? "link" : null;
  if (tag === "button" || tag === "summary") return "button";
  if (tag === "select") {
    const s = el as HTMLSelectElement;
    return s.multiple || s.size > 1 ? "listbox" : "combobox";
  }
  if (tag === "textarea") return "textbox";
  if (tag === "input") {
    const type = ((el as HTMLInputElement).type || "text").toLowerCase();
    if (type === "hidden") return null;
    if (type === "checkbox" || type === "radio") return type;
    if (["button", "submit", "reset", "image", "file"].includes(type)) return "button";
    if (type === "range") return "slider";
    if (type === "number") return "spinbutton";
    if (type === "search") return "searchbox";
    return "textbox";
  }
  if ((el as HTMLElement).isContentEditable && el.getAttribute("contenteditable") !== null) {
    const parent = el.parentElement as HTMLElement | null;
    if (!parent?.isContentEditable) return "textbox";
  }
  return null;
}

/** A pop-up that has no role: fixed, stacked high and covering at least a quarter of the viewport. */
function isOverlay(el: Element): boolean {
  if (!(el instanceof HTMLElement)) return false;
  const win = el.ownerDocument.defaultView;
  if (!win) return false;
  const cs = win.getComputedStyle(el);
  if (cs.position !== "fixed" || (parseInt(cs.zIndex, 10) || 0) < 100) return false;
  const r = el.getBoundingClientRect();
  return r.width * r.height >= 0.25 * win.innerWidth * win.innerHeight;
}

function containerRole(el: Element): "form" | "dialog" | null {
  const role = el.getAttribute("role");
  if (el.localName === "form" || role === "form" || role === "search") return "form";
  if ((el.localName === "dialog" && (el as HTMLDialogElement).open) || role === "dialog" || role === "alertdialog") {
    return "dialog";
  }
  if (isOverlay(el)) return "dialog";
  return null;
}

/** Visible text of a subtree, skipping form-control internals and non-content tags; img alt included. */
export function textOf(node: Node, max = LIMITS.label): string {
  const out: string[] = [];
  let len = 0;
  const visit = (n: Node) => {
    if (len > max) return;
    if (n.nodeType === Node.TEXT_NODE) {
      const t = n.textContent ?? "";
      out.push(t);
      len += t.length;
      return;
    }
    if (n.nodeType !== Node.ELEMENT_NODE && n.nodeType !== Node.DOCUMENT_FRAGMENT_NODE) return;
    const el = n as Element;
    if (n.nodeType === Node.ELEMENT_NODE) {
      if (SKIP.has(el.localName) || ["select", "textarea", "input"].includes(el.localName)) return;
      if (el.localName === "img") {
        out.push(` ${el.getAttribute("alt") ?? ""} `);
        return;
      }
      if (el.getAttribute("aria-hidden") === "true") return;
      const sr = shadowOf(el);
      if (sr) {
        sr.childNodes.forEach(visit);
        return;
      }
    }
    n.childNodes.forEach(visit);
  };
  visit(node);
  return clean(out.join(" "), max);
}

function byIdInScope(el: Element, id: string): Element | null {
  const root = el.getRootNode() as Document | ShadowRoot;
  return root.getElementById?.(id) ?? el.ownerDocument.getElementById(id);
}

export function accessibleName(el: Element): string {
  const labelledby = el.getAttribute("aria-labelledby");
  if (labelledby) {
    const t = clean(
      labelledby.split(/\s+/).map((id) => { const r = byIdInScope(el, id); return r ? textOf(r) : ""; }).join(" "),
    );
    if (t) return t;
  }
  const aria = clean(el.getAttribute("aria-label"));
  if (aria) return aria;
  const tag = el.localName;
  if (tag === "input") {
    const input = el as HTMLInputElement;
    const type = (input.type || "text").toLowerCase();
    if (["button", "submit", "reset"].includes(type)) {
      return clean(input.value) || (type === "submit" ? "Submit" : type === "reset" ? "Reset" : "");
    }
    if (type === "image") return clean(input.alt) || "Submit";
  }
  const labels = (el as HTMLInputElement).labels;
  if (labels && labels.length) {
    const t = clean(Array.from(labels).map((l) => textOf(l)).join(" "));
    if (t) return t;
  }
  if (["input", "textarea", "select"].includes(tag)) {
    const t = clean(el.getAttribute("placeholder")) || clean(el.getAttribute("title"));
    if (t) return t;
    return clean(el.getAttribute("name"));
  }
  return textOf(el) || clean(el.getAttribute("title"));
}

export function isSensitive(el: Element): boolean {
  if (isBookingContactField(el)) return true;
  if (el.localName !== "input" && el.localName !== "textarea") return false;
  const input = el as HTMLInputElement;
  if ((input.type || "").toLowerCase() === "password") return true;
  const ac = (el.getAttribute("autocomplete") ?? "").toLowerCase().split(/\s+/);
  if (ac.some((t) => SENSITIVE_AUTOCOMPLETE.has(t))) return true;
  return SENSITIVE_NAME.test(`${el.getAttribute("name") ?? ""} ${el.id}`);
}

export function valueOf(el: Element, role: string): string | null | undefined {
  if (role === "checkbox" || role === "radio" || role === "switch") {
    const checked = el.localName === "input" ? (el as HTMLInputElement).checked : el.getAttribute("aria-checked") === "true";
    return checked ? "checked" : "unchecked";
  }
  if (el.localName === "select") {
    const s = el as HTMLSelectElement;
    return clean(Array.from(s.selectedOptions).map((o) => o.text).join(", "), LIMITS.value);
  }
  if (el.localName === "input" || el.localName === "textarea") {
    const type = ((el as HTMLInputElement).type || "").toLowerCase();
    if (["button", "submit", "reset", "image", "file"].includes(type)) return undefined;
    return ((el as HTMLInputElement).value ?? "").slice(0, LIMITS.value);
  }
  if (role === "textbox" && (el as HTMLElement).isContentEditable) {
    return ((el as HTMLElement).innerText ?? "").slice(0, LIMITS.value);
  }
  const expanded = el.getAttribute("aria-expanded");
  if (expanded !== null) return expanded === "true" ? "expanded" : "collapsed";
  if (el.localName === "summary") {
    const details = el.parentElement;
    if (details?.localName === "details") return (details as HTMLDetailsElement).open ? "expanded" : "collapsed";
  }
  return undefined;
}

export function actionsOf(el: Element, role: string): ElementAction[] {
  const acts: ElementAction[] = [];
  const type = el.localName === "input" ? ((el as HTMLInputElement).type || "").toLowerCase() : "";
  if (type === "file") return acts; // uploads are not supported
  if (el.localName === "select") {
    acts.push("select");
  } else if (FILL_ROLES.has(role) || (role === "combobox" && ["input", "textarea"].includes(el.localName))) {
    acts.push("fill");
  } else if (CLICK_ROLES.has(role) || role === "combobox") {
    acts.push("click");
  }
  if (el.getAttribute("aria-expanded") !== null || el.localName === "summary") {
    if (!acts.includes("click")) acts.push("click");
    acts.push("expand");
  }
  return acts;
}

/** Form submit controls are commit controls (spec §3.3). */
export function isSubmitControl(el: Element): boolean {
  if (el instanceof HTMLInputElement) return el.type === "submit" || el.type === "image";
  if (el instanceof HTMLButtonElement) return el.form !== null && (el.type === "submit" || !el.hasAttribute("type"));
  return false;
}

function isEnabled(el: Element, modal: Element | null): boolean {
  if ((el as HTMLInputElement).matches?.(":disabled")) return false;
  if (el.closest("[aria-disabled='true']") || el.closest("[inert]")) return false;
  if (modal && !composedContains(modal, el)) return false; // behind an open modal dialog
  return true;
}

function fingerprint(el: Element, role: string, label: string): string {
  return `${el.localName}|${role}|${label}`;
}

export function currentFingerprint(el: Element): string | null {
  const role = roleOf(el) ?? containerRole(el);
  return role ? fingerprint(el, role, accessibleName(el)) : null;
}

function describeRegion(el: Element): string {
  const id = el.id ? `#${el.id}` : "";
  const name = clean(el.getAttribute("aria-label") ?? el.getAttribute("title") ?? "", 60);
  return `${el.localName}${id}${name ? ` "${name}"` : ""}`;
}

// ---- tables ----------------------------------------------------------------------------------------

export interface TableData {
  columns: string[];
  rows: (string | null)[][];
  caption: string | null;
}

export function readTable(table: HTMLTableElement): TableData {
  const cell = (c: Element) => clean(textOf(c, LIMITS.tableCell), LIMITS.tableCell) || null;
  const allRows = Array.from(table.rows).filter((r) => isRendered(r));
  let columns: string[] = [];
  let body = allRows;
  const headRow = table.tHead?.rows[0] ?? (allRows[0] && Array.from(allRows[0].cells).every((c) => c.localName === "th") ? allRows[0] : null);
  if (headRow) {
    columns = Array.from(headRow.cells).map((c) => cell(c) ?? "");
    body = allRows.filter((r) => r !== headRow && r.parentElement !== table.tHead);
  }
  return {
    columns,
    rows: body.map((r) => Array.from(r.cells).map(cell)),
    caption: table.caption ? clean(textOf(table.caption)) : null,
  };
}

// ---- observation -------------------------------------------------------------------------------------

interface Ctx {
  reg: Registry;
  modal: Element | null;
  elements: ObservedElement[];
  hiddenControls: number;
  omitted: { region: string; reason: OmissionReason }[];
  headings: string[];
  text: string[];
  textLen: number;
  tables: PageObservation["content"]["tables"];
  seenText: Set<string>;
  registryFull: boolean;
}

const TEXT_TAGS = new Set(["p", "li", "blockquote", "figcaption", "dd", "dt", "pre", "caption"]);

function findModal(doc: Document): Element | null {
  try {
    const m = doc.querySelector("dialog:modal");
    if (m) return m;
  } catch {
    /* :modal unsupported */
  }
  return Array.from(doc.querySelectorAll("[aria-modal='true']")).find((e) => isRendered(e)) ?? null;
}

function visit(el: Element, parentId: string | null, ctx: Ctx): void {
  const tag = el.localName;
  if (SKIP.has(tag)) return; // an icon svg inside a control is covered by the control's label
  if (tag === "input" && (el as HTMLInputElement).type === "hidden") return;

  const rendered = isRendered(el);
  const role = roleOf(el);
  const container = role ? null : containerRole(el);

  if (!rendered) {
    // display:none / visibility:hidden / zero-size subtree: nothing inside is usable. Count controls.
    if (role) ctx.hiddenControls++;
    ctx.hiddenControls += el.querySelectorAll("button, a[href], input:not([type=hidden]), select, textarea").length;
    return;
  }

  let myId = parentId;
  if (role || container) {
    if (ctx.reg.entries.size >= LIMITS.registryCap) {
      ctx.registryFull = true;
    } else {
      const id = ctx.reg.idFor(el);
      const label = accessibleName(el);
      const sensitive = role ? isSensitive(el) : false;
      const record: ObservedElement = {
        id,
        parent: parentId,
        role: role ?? container!,
        label,
        visible: inViewport(el),
        enabled: isEnabled(el, ctx.modal),
        actions: role ? actionsOf(el, role) : [],
      };
      if (role && isSubmitControl(el)) record.submit = true;
      if (role) {
        const v = sensitive ? null : valueOf(el, role);
        if (v !== undefined) record.value = v;
        if (sensitive) ctx.omitted.push({ region: `${role} "${label}" value`, reason: "sensitive" });
        if (tag === "select") {
          record.options = Array.from((el as HTMLSelectElement).options).slice(0, 200).map((o) => clean(o.text));
        }
      }
      ctx.reg.entries.set(id, { ref: new WeakRef(el), fingerprint: fingerprint(el, record.role, label), record, sensitive });
      ctx.reg.order.push(id);
      ctx.elements.push(record);
      if (container) myId = id;
    }
    if (role && tag !== "summary") return; // a control's subtree is its label, already captured
  }

  // Content.
  if (/^h[1-6]$/.test(tag) || el.getAttribute("role") === "heading") {
    const level = /^h[1-6]$/.test(tag) ? tag[1] : el.getAttribute("aria-level") ?? "2";
    const t = textOf(el);
    if (t && ctx.headings.length < LIMITS.headings) ctx.headings.push(`h${level}: ${t}`);
  } else if (TEXT_TAGS.has(tag) && ctx.textLen < LIMITS.textTotal) {
    const t = textOf(el, LIMITS.textItem);
    if (t && t.length > 1 && !ctx.seenText.has(t)) {
      ctx.seenText.add(t);
      ctx.text.push(t);
      ctx.textLen += t.length;
    }
  }
  if (tag === "table" && el.getAttribute("role") !== "presentation" && ctx.tables.length < LIMITS.tables) {
    const table = el as HTMLTableElement;
    const data = readTable(table);
    if (data.rows.length) {
      const id = ctx.reg.tableIdFor(table);
      ctx.reg.tables.set(id, new WeakRef(table));
      const truncated = data.rows.length > LIMITS.tableRowsInObservation;
      ctx.tables.push({
        id,
        caption: data.caption,
        columns: data.columns,
        rows: data.rows.slice(0, LIMITS.tableRowsInObservation),
        ...(truncated ? { truncated: true } : {}),
      });
    }
  }
  if (tag === "canvas") {
    const r = el.getBoundingClientRect();
    if (r.width >= 50 && r.height >= 50) {
      ctx.omitted.push({ region: `${describeRegion(el)} ${Math.round(r.width)}x${Math.round(r.height)}`, reason: "canvas" });
    }
    return;
  }
  if (tag === "iframe" || tag === "frame") {
    let doc: Document | null = null;
    try {
      doc = (el as HTMLIFrameElement).contentDocument;
    } catch {
      doc = null;
    }
    if (doc?.body) {
      ctx.reg.watchRoot(doc);
      visit(doc.body, myId, ctx);
    } else {
      const src = (el as HTMLIFrameElement).src;
      let origin = src;
      try { origin = new URL(src).origin; } catch { /* keep raw */ }
      ctx.omitted.push({ region: `iframe ${origin || "(no src)"}`, reason: "cross_origin_frame" });
    }
    return;
  }
  checkVirtualised(el, ctx);

  const sr = shadowOf(el);
  if (sr) {
    ctx.reg.watchRoot(sr);
    for (const child of Array.from(sr.children)) visit(child, myId, ctx);
    // Light-DOM children are projected through slots; visit them too.
  }
  for (const child of Array.from(el.children)) visit(child, myId, ctx);
}

function checkVirtualised(el: Element, ctx: Ctx): void {
  const rowcount = Number(el.getAttribute("aria-rowcount"));
  if (rowcount > 0) {
    const shown = el.querySelectorAll("[role=row], tr").length;
    if (rowcount > shown) {
      ctx.omitted.push({ region: `${describeRegion(el)} shows ${shown} of ${rowcount} rows`, reason: "virtualised" });
    }
    return;
  }
  const first = el.firstElementChild;
  const setsize = Number(first?.getAttribute("aria-setsize"));
  if (setsize > 0) {
    const shown = Array.from(el.children).filter((c) => c.hasAttribute("aria-setsize")).length;
    if (setsize > shown) {
      ctx.omitted.push({ region: `${describeRegion(el)} shows ${shown} of ${setsize} items`, reason: "virtualised" });
    }
  }
}

export function observe(reg: Registry, explicit: ObserveOptions = {}): PageObservation {
  const opts = { ...reg.observeDefaults, ...explicit };
  const doc = document;
  reg.watch(doc);
  reg.entries.clear();
  reg.order = [];
  reg.tables.clear();
  reg.snapshotId = reg.newSnapshotId();

  const ctx: Ctx = {
    reg,
    modal: findModal(doc),
    elements: [],
    hiddenControls: 0,
    omitted: [],
    headings: [],
    text: [],
    textLen: 0,
    tables: [],
    seenText: new Set(),
    registryFull: false,
  };
  if (doc.body) visit(doc.body, null, ctx);

  if (ctx.hiddenControls) ctx.omitted.push({ region: `${ctx.hiddenControls} hidden controls`, reason: "hidden" });
  if (ctx.registryFull) ctx.omitted.push({ region: `controls beyond ${LIMITS.registryCap}`, reason: "size_cap" });

  const maxElements = Math.max(1, Math.min(opts.max_elements ?? LIMITS.maxElements, LIMITS.registryCap));
  let elements = ctx.elements;
  let truncated = ctx.registryFull;
  if (elements.length > maxElements) {
    ctx.omitted.push({
      region: `elements ${maxElements + 1}-${elements.length} (use expand_region with offset ${maxElements})`,
      reason: "size_cap",
    });
    elements = elements.slice(0, maxElements);
    truncated = true;
  }
  if (ctx.tables.some((t) => t.truncated)) truncated = true;

  const obs: PageObservation = {
    schema_version: "1.0",
    snapshot_id: reg.snapshotId,
    tab_id: reg.tabId,
    frame_id: reg.frameId,
    document_generation: reg.generation,
    url: location.href.slice(0, 2048),
    title: clean(doc.title, 500),
    elements,
    content: { headings: ctx.headings, text: ctx.text, tables: ctx.tables },
    completeness: { truncated, omitted: ctx.omitted },
    signals: detectSignals(doc),
    observed_at: new Date().toISOString(),
  };

  // Byte cap: drop text first, then halve the element page until it fits.
  const maxBytes = opts.max_bytes ?? LIMITS.maxBytes;
  const size = () => JSON.stringify(obs).length;
  if (size() > maxBytes && obs.content.text?.length) {
    obs.content.text = [];
    obs.completeness.truncated = true;
    obs.completeness.omitted!.push({ region: "page text", reason: "size_cap" });
  }
  while (size() > maxBytes && obs.elements.length > 1) {
    const keep = Math.floor(obs.elements.length / 2);
    obs.elements = obs.elements.slice(0, keep);
    obs.completeness.truncated = true;
    obs.completeness.omitted!.push({ region: `elements beyond ${keep} (byte cap)`, reason: "size_cap" });
  }
  return obs;
}
