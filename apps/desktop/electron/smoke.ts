// End-to-end smoke test (T-E2E-01/02, T-SEC-01). Runs only when RAVEN_SMOKE=1.
// Drives the real renderer: real text input via insertText, real button click, reply read from the DOM.
import { app, type BrowserWindow } from "electron";
import { writeFileSync } from "node:fs";

const SMOKE_TEXT = process.env.RAVEN_SMOKE_TEXT ?? "Reply with the single word: ready";
const TIMEOUT_MS = 90_000;

async function waitFor<T>(w: BrowserWindow, expr: string, timeoutMs: number): Promise<T> {
  const start = Date.now();
  for (;;) {
    const v = (await w.webContents.executeJavaScript(expr)) as T;
    if (v) return v;
    if (Date.now() - start > timeoutMs) throw new Error(`timeout waiting for: ${expr}`);
    await new Promise((r) => setTimeout(r, 200));
  }
}

async function screenshot(w: BrowserWindow, out: Record<string, unknown>) {
  if (!process.env.RAVEN_SMOKE_SCREENSHOT) return;
  // Hidden windows are not repainted; show without stealing focus, then let two frames paint.
  w.showInactive();
  await w.webContents.executeJavaScript(
    `new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(r, 150))))`,
  );
  const img = await w.webContents.capturePage();
  writeFileSync(process.env.RAVEN_SMOKE_SCREENSHOT, img.toPNG());
  out.screenshot = process.env.RAVEN_SMOKE_SCREENSHOT;
}

/** View mode (RAVEN_SMOKE_VIEW_CHAT=<chat id>): open an existing chat and read its documents panel. */
async function runView(w: BrowserWindow, chatId: string, out: Record<string, unknown>): Promise<number> {
  w.setSize(1500, 900);
  if (!/^[A-Za-z0-9_-]{1,64}$/.test(chatId)) throw new Error("bad chat id");
  await waitFor(w, `!!document.querySelector('[data-chat-id="${chatId}"]')`, 15_000);
  await w.webContents.executeJavaScript(`document.querySelector('[data-chat-id="${chatId}"]').click()`);
  const panel = await waitFor<Record<string, unknown>>(w, `(() => {
    const p = document.querySelector('[data-testid=documents]');
    const t = p && p.querySelector('.doc-table');
    const open = p && p.querySelector('[data-testid=open-docx], [data-testid=open-xlsx], [data-testid=open-aep]');
    const play = p && p.querySelector('[data-testid=open-mp4]');
    const banner = document.querySelector('[data-testid=task-banner]');
    if (!t && !open && !banner) return null;
    return { banner: banner ? banner.textContent : null,
             documents: p ? [...p.querySelectorAll('.doc-item')].map(e => e.textContent) : [],
             header: t ? [...t.querySelectorAll('th')].map(e => e.textContent) : [],
             rows: t ? [...t.querySelectorAll('tbody tr')].map(r => [...r.querySelectorAll('td')].map(e => e.textContent)) : [],
             open_enabled: open ? !open.disabled : null,
             play_enabled: play ? !play.disabled : null,
             open_label: open ? open.textContent : null };
  })()`, 15_000);
  out.view = panel;
  await screenshot(w, out);
  return panel ? 0 : 1;
}

export async function runSmoke(w: BrowserWindow): Promise<void> {
  const out: Record<string, unknown> = {};
  let code = 1;
  try {
    await new Promise<void>((r) => (w.webContents.isLoading() ? w.webContents.once("did-finish-load", () => r()) : r()));
    if (process.env.RAVEN_SMOKE_VIEW_CHAT) {
      code = await runView(w, process.env.RAVEN_SMOKE_VIEW_CHAT, out);
      process.stdout.write(`RAVEN_SMOKE_RESULT ${JSON.stringify(out)}\n`);
      app.exit(code);
      return;
    }
    out.isolation = await w.webContents.executeJavaScript(
      `({ require: typeof require, process: typeof process, module: typeof module,
          api: Object.keys(window.raven).sort(), frozen: Object.isFrozen(window.raven) })`,
    );
    await waitFor(w, `document.querySelector('[data-testid=new-chat]') && !document.querySelector('[data-testid=new-chat]').disabled`, 10_000);
    await w.webContents.executeJavaScript(`document.querySelector('[data-testid=new-chat]').click()`);
    await waitFor(w, `document.activeElement && document.activeElement.dataset.testid === 'composer'`, 10_000);
    w.webContents.insertText(SMOKE_TEXT);
    await waitFor(w, `document.querySelector('[data-testid=composer]').value.length > 0`, 5_000);
    await w.webContents.executeJavaScript(`document.querySelector('[data-testid=send]').click()`);
    const result = await waitFor<Record<string, unknown>>(
      w,
      `(() => {
        const a = [...document.querySelectorAll('[data-role=assistant]')].pop();
        const err = document.querySelector('[data-testid=error]');
        if (document.querySelector('.msg.pending')) return null;
        if (a) return { kind: 'reply', text: a.querySelector('.msg-text').textContent,
                        badge: a.querySelector('.badge') ? a.querySelector('.badge').textContent : null,
                        meta: a.querySelector('.msg-meta').textContent };
        if (err) return { kind: 'error', text: err.textContent };
        return null;
      })()`,
      TIMEOUT_MS,
    );
    out.result = result;
    out.userEcho = await w.webContents.executeJavaScript(
      `[...document.querySelectorAll('[data-role=user] .msg-text')].map(e => e.textContent)`,
    );
    await screenshot(w, out);
    const iso = out.isolation as { require: string; process: string; api: string[]; frozen: boolean };
    const isolated = iso.require === "undefined" && iso.process === "undefined" && iso.frozen &&
      JSON.stringify(iso.api) === JSON.stringify(["approveTask", "attachFootage", "chatTasks", "controlTask", "createChat", "getChat", "getDocument", "getFootage", "getTask", "importAfterEffects", "listChats",
        "listDocuments", "openDocument", "openaiKey", "sendMessage", "status", "taskEvents", "voice"]);
    code = isolated && result.kind === "reply" ? 0 : 1;
  } catch (e) {
    out.exception = String(e);
  }
  process.stdout.write(`RAVEN_SMOKE_RESULT ${JSON.stringify(out)}\n`);
  app.exit(code);
}
