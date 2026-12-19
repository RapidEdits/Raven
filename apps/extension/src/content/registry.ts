/**
 * Element registry: maps observation IDs (e<n>, t<n>) to live DOM nodes for ONE document.
 *
 * - IDs are stable for the life of the document (a WeakMap numbers each node once), so the same
 *   element keeps the same ID across snapshots. A new document gets a new content-script instance and
 *   therefore a new registry: IDs from a previous page can never resolve.
 * - Only the latest snapshot is actionable. Each entry stores a fingerprint (role + label + tag) so a
 *   node that was reused for different content is reported stale instead of being acted on.
 * - A document-wide MutationObserver counts changes; actions use it to wait for the page to settle
 *   and to report whether anything changed.
 */

import type { ObservedElement } from "../../../../packages/contracts/src/index.ts";

export interface Entry {
  ref: WeakRef<Element>;
  fingerprint: string;
  record: ObservedElement;
  sensitive: boolean;
  /** Optional: how to recompute this entry's fingerprint from the live node (for nodes the generic roleOf cannot see). */
  liveFingerprint?: (el: Element) => string | null;
}

export class Registry {
  tabId = "unknown";
  frameId = "0";
  generation = 0;
  snapshotId = "";
  /** Elements from the latest snapshot, in document order (all of them, not just the emitted page). */
  entries = new Map<string, Entry>();
  order: string[] = [];
  tables = new Map<string, WeakRef<HTMLTableElement>>();
  mutations = 0;
  lastMutationAt = 0;
  /** Size limits for observations taken after actions (set by the caller, e.g. smaller for the model). */
  observeDefaults: { max_elements?: number; max_bytes?: number } = {};

  private ids = new WeakMap<Node, string>();
  private nextElement = 1;
  private nextTable = 1;
  private snapshotCounter = 0;
  private observer: MutationObserver | null = null;

  idFor(el: Element): string {
    let id = this.ids.get(el);
    if (!id) {
      id = `e${this.nextElement++}`;
      this.ids.set(el, id);
    }
    return id;
  }

  tableIdFor(el: HTMLTableElement): string {
    let id = this.ids.get(el);
    if (!id) {
      id = `t${this.nextTable++}`;
      this.ids.set(el, id);
    }
    return id;
  }

  newSnapshotId(): string {
    const rand = Math.random().toString(36).slice(2, 6);
    return `s${this.generation}.${++this.snapshotCounter}.${rand}`;
  }

  watch(doc: Document): void {
    if (this.observer) return;
    this.observer = new MutationObserver((records) => {
      this.mutations += records.length;
      this.lastMutationAt = performance.now();
    });
    this.observer.observe(doc, { subtree: true, childList: true, attributes: true, characterData: true });
  }

  /** Watch an extra root (open shadow root or same-origin frame document) for changes too. */
  watchRoot(root: Node): void {
    this.observer?.observe(root, { subtree: true, childList: true, attributes: true, characterData: true });
  }

  /** Wait until no DOM mutations for `quietMs`, or `maxMs` elapses. Starts with two animation frames. */
  async settle(quietMs = 200, maxMs = 2000): Promise<{ settled: boolean; waited_ms: number }> {
    const start = performance.now();
    await new Promise<void>((r) => requestAnimationFrame(() => requestAnimationFrame(() => r())));
    while (performance.now() - start < maxMs) {
      const idle = performance.now() - Math.max(this.lastMutationAt, start);
      if (idle >= quietMs) return { settled: true, waited_ms: Math.round(performance.now() - start) };
      await new Promise((r) => setTimeout(r, Math.min(50, quietMs)));
    }
    return { settled: false, waited_ms: Math.round(performance.now() - start) };
  }
}
