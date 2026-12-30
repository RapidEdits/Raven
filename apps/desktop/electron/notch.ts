// Raven's notch: a see-through strip at the top centre of the main display. Only the drawn shape takes the mouse;
// everywhere else clicks fall through to the app below (D084).
import { BrowserWindow, screen } from "electron";
import { join } from "node:path";
import { serviceRequest } from "./service";

const WIDTH = 720; // room for the widest state and its ears
const HEIGHT = 260;
const EDGE = 6; // a little slack around the shape, so its edge is easy to hit
const POLL_MS = 40;

export type Shape = { width: number; height: number; driving: boolean };

let win: BrowserWindow | null = null;
let shape: Shape = { width: 172, height: 32, driving: false };
let timer: ReturnType<typeof setInterval> | null = null;
let hovering = false;
let inside = false; // the pointer, whoever moves it, is over the shape
let last = { x: -1, y: -1 };
let sent = "";
let sentAt = 0;
let inUse: boolean | null = null; // the user's own mouse is at work in the notch; null: the service cannot tell

function bounds() {
  const { x, y, width } = screen.getPrimaryDisplay().bounds;
  return { x: Math.round(x + (width - WIDTH) / 2), y, width: WIDTH, height: HEIGHT };
}

function area() {
  const b = bounds();
  const left = Math.round(b.x + (WIDTH - shape.width) / 2);
  return { x: left - EDGE, y: b.y, width: shape.width + 2 * EDGE, height: Math.max(shape.height, 2) + EDGE };
}

/** The service must know where the notch is: using it does not count as taking the mouse from Raven. */
function report() {
  if (!win) return;
  const r = screen.dipToScreenRect(win, area());
  const body = { rect: [r.x, r.y, r.x + r.width, r.y + r.height], open: hovering };
  const key = JSON.stringify(body);
  // While Raven works and the pointer is here, ask often whose pointer it is.
  if (key === sent && Date.now() - sentAt < (shape.driving && inside ? 80 : 2000)) return;
  sent = key;
  sentAt = Date.now();
  void serviceRequest<{ in_use: boolean | null }>("POST", "/overlay/notch", body).then((r) => {
    inUse = r.ok ? (r.data.in_use ?? null) : null;
  });
}

function tick() {
  if (!win || win.isDestroyed()) return;
  const p = screen.getCursorScreenPoint();
  const a = area();
  inside = p.x >= a.x && p.x < a.x + a.width && p.y >= a.y && p.y < a.y + a.height;
  // While Raven works, the user's own mouse opens the notch: not Raven's pointer passing by, nor one left resting here,
  // which would keep Raven from everything under the notch. Without an answer, a pointer that moves within the shape does.
  const wasInside = last.x >= a.x && last.x < a.x + a.width && last.y >= a.y && last.y < a.y + a.height;
  const moved = p.x !== last.x || p.y !== last.y;
  last = p;
  const next = inside && (!shape.driving || (inUse ?? (hovering || (wasInside && moved))));
  if (next !== hovering) {
    hovering = next;
    win.setIgnoreMouseEvents(!hovering);
    win.webContents.send("raven:notchHover", hovering);
  }
  report();
}

export function setShape(next: Shape): void {
  // While Raven types into another app the notch must never take the keyboard; its buttons still work.
  if (win && next.driving !== shape.driving) {
    win.setFocusable(!next.driving);
    win.setSkipTaskbar(true);
  }
  shape = next;
  report();
}

/** From the shortcut: open the notch and put the cursor in its input. */
export function openNotch(): boolean {
  if (!win || win.isDestroyed()) return false;
  if (!shape.driving) win.focus();
  win.webContents.send("raven:notchOpen");
  return true;
}

export function notchWindow(): BrowserWindow | null {
  return win;
}

export function closeNotch(): void {
  if (timer) clearInterval(timer);
  timer = null;
  if (!win) return;
  win.destroy();
  win = null;
  hovering = inside = false;
  inUse = null;
  sent = "";
  screen.removeListener("display-metrics-changed", place);
  void serviceRequest("POST", "/overlay/notch", { rect: null, open: false });
}

function place() {
  win?.setBounds(bounds());
}

export function showNotch(page: string, guard: (w: BrowserWindow) => void): void {
  if (win) return;
  shape = { width: 172, height: 32, driving: false };
  const w = new BrowserWindow({
    ...bounds(),
    title: "Raven notch",
    transparent: true,
    backgroundColor: "#00000000",
    frame: false,
    resizable: false,
    movable: false,
    minimizable: false,
    maximizable: false,
    fullscreenable: false,
    skipTaskbar: true,
    hasShadow: false,
    show: false,
    webPreferences: {
      preload: join(__dirname, "preload.cjs"),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      webSecurity: true,
      spellcheck: false,
      backgroundThrottling: false,
    },
  });
  win = w;
  guard(w);
  w.setAlwaysOnTop(true, "screen-saver");
  w.setIgnoreMouseEvents(true);
  // Raven's view of the screen must show the app under the notch. Tests that photograph the notch opt out.
  if (!process.env.RAVEN_NOTCH_CAPTURE) w.setContentProtection(true);
  w.on("closed", () => {
    if (win === w) { win = null; if (timer) clearInterval(timer); timer = null; }
  });
  w.once("ready-to-show", () => {
    if (w.isDestroyed()) return;
    w.setBounds(bounds()); // Windows may have kept it inside the work area
    w.showInactive();
    timer = setInterval(tick, POLL_MS);
  });
  screen.on("display-metrics-changed", place);
  void w.loadFile(page);
}
