/**
 * Test harness: serves tests/fixtures/pages on two loopback ports (so a cross-origin iframe is really
 * cross-origin), launches the installed Google Chrome headless through playwright-core, and injects the
 * BUILT content bundle (dist/content.js) into each page. Tests then talk to it via __raven.handle, the
 * same handler the extension's message listener calls.
 *
 * Difference from the real extension: the bundle runs in the page's main world instead of the
 * extension's isolated world, and chrome.dom (closed shadow roots) is unavailable.
 */

import { createServer, type Server } from "node:http";
import { readFile } from "node:fs/promises";
import { extname, join, normalize, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium, type Browser, type Page } from "playwright-core";
import type { ActionRequest, ActionResult, PageObservation } from "../../../packages/contracts/src/index.ts";

const here = fileURLToPath(new URL(".", import.meta.url));
export const FIXTURES = resolve(here, "../../../tests/fixtures/pages");
export const CONTENT_BUNDLE = resolve(here, "../dist/content.js");
export const SCHEMAS = resolve(here, "../../../packages/contracts/schemas");

const TYPES: Record<string, string> = { ".html": "text/html; charset=utf-8", ".js": "text/javascript" };

function serve(): Promise<{ server: Server; port: number }> {
  return new Promise((ok) => {
    const server = createServer(async (req, res) => {
      const path = normalize(decodeURIComponent(new URL(req.url ?? "/", "http://x").pathname)).replace(/^[/\\]+/, "");
      const file = join(FIXTURES, path);
      if (!file.startsWith(FIXTURES)) { res.writeHead(403).end(); return; }
      try {
        const body = await readFile(file);
        // Simulates a slow server response for a form-submission target (navigation outlasts settle()).
        if (path.startsWith("slow-")) await new Promise((r) => setTimeout(r, 800));
        res.writeHead(200, { "content-type": TYPES[extname(file)] ?? "application/octet-stream" }).end(body);
      } catch {
        res.writeHead(404).end("not found");
      }
    });
    server.listen(0, "127.0.0.1", () => ok({ server, port: (server.address() as { port: number }).port }));
  });
}

export interface Harness {
  browser: Browser;
  port: number;
  crossPort: number;
  open(path: string): Promise<Fixture>;
  close(): Promise<void>;
}

export interface Fixture {
  page: Page;
  observe(options?: Record<string, unknown>): Promise<PageObservation>;
  act(req: Partial<ActionRequest> & Pick<ActionRequest, "action">): Promise<{ result: ActionResult; observation?: PageObservation }>;
  /** Element ID whose label matches (exact, case-insensitive), from the given observation. */
  id(obs: PageObservation, label: string): string;
}

let seq = 0;

export async function startHarness(): Promise<Harness> {
  const a = await serve();
  const b = await serve();
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  const bundle = await readFile(CONTENT_BUNDLE, "utf8");

  const open = async (path: string): Promise<Fixture> => {
    const page = await browser.newPage({ viewport: { width: 1000, height: 700 } });
    await page.goto(`http://127.0.0.1:${a.port}/${path}`, { waitUntil: "load" });
    await page.addScriptTag({ content: bundle });
    const call = <T>(msg: object) =>
      page.evaluate((m) => (globalThis as unknown as { __raven: { handle: (x: object) => Promise<unknown> } }).__raven.handle(m), msg) as Promise<T>;
    let last: PageObservation | null = null;
    const fixture: Fixture = {
      page,
      async observe(options = {}) {
        last = await call<PageObservation>({ type: "raven", op: "observe", options: { tab_id: "7", ...options } });
        return last;
      },
      async act(req) {
        const full: ActionRequest = {
          task_id: "test", action_id: `a${++seq}`, snapshot_id: last?.snapshot_id ?? "none", tab_id: "7",
          target_id: null, arguments: {}, ...req,
        };
        const res = await call<{ result: ActionResult; observation?: PageObservation }>({ type: "raven", op: "act", request: full });
        if (res.observation) last = res.observation;
        return res;
      },
      id(obs, label) {
        const hit = obs.elements.filter((e) => e.label.toLowerCase() === label.toLowerCase());
        if (hit.length !== 1) throw new Error(`expected one element labelled "${label}", found ${hit.length}`);
        return hit[0].id;
      },
    };
    return fixture;
  };

  return {
    browser,
    port: a.port,
    crossPort: b.port,
    open,
    async close() {
      await browser.close();
      a.server.close();
      b.server.close();
    },
  };
}
