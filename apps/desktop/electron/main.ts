// Electron main process: window lifecycle, validated IPC, service access.
import { app, BrowserWindow, dialog, globalShortcut, ipcMain, Menu, screen, session, shell, Tray, type IpcMainInvokeEvent } from "electron";
import { openAsBlob } from "node:fs";
import { realpath, lstat, readFile } from "node:fs/promises";
import { basename, join, resolve, sep } from "node:path";
import { pathToFileURL } from "node:url";
import { dataDir, endSession, ensureService, serviceRequest, stopService, type Result } from "./service";
import { closeNotch, openNotch, setShape, showNotch } from "./notch";
import type { Preferences, ServiceStatus } from "../src/renderer/global";
import type { ChatSummary, TaskState } from "../../../packages/contracts/src/index";

const ID_RE = /^[A-Za-z0-9_-]{1,64}$/;
const MAX_TEXT = 8000;
const MAX_AEP_BYTES = 64 * 1024 * 1024;
const RENDERER_INDEX = join(__dirname, "..", "dist", "renderer", "index.html");
const NOTCH_INDEX = join(__dirname, "..", "dist", "renderer", "notch.html");
const TRUSTED = new Set([RENDERER_INDEX, NOTCH_INDEX].map((path) => pathToFileURL(path).href));
const ATTACHMENTS = ["docx", "pdf", "xlsx"];

let win: BrowserWindow | null = null;
let tray: Tray | null = null;
let quitting = false;

type DocInfo = {
  abs_path: string;
  file_ok: boolean;
  format?: "docx" | "xlsx" | "aep" | "mp4";
  render_abs_path?: string;
  render_ok?: boolean;
  [k: string]: unknown;
};

async function fetchDocument(docId: unknown, version: unknown): Promise<Result<DocInfo>> {
  if (typeof docId !== "string" || !ID_RE.test(docId)) return invalid("Bad document id.");
  if (version !== undefined && version !== null && !(Number.isInteger(version) && (version as number) >= 1)) return invalid("Bad version.");
  return serviceRequest<DocInfo>("GET", `/documents/${docId}${version ? `?version=${version}` : ""}`);
}

function invalid(message: string): Result<never> {
  return { ok: false, error: { code: "invalid_request", message, retryable: false } };
}

/** Only our own bundled renderer may call privileged IPC. */
function trustedSender(e: IpcMainInvokeEvent): boolean {
  return !!e.senderFrame && TRUSTED.has(e.senderFrame.url);
}

function handle(channel: string, fn: (...args: unknown[]) => Promise<Result<unknown>>): void {
  ipcMain.handle(channel, async (e, ...args) => {
    if (!trustedSender(e)) return invalid("Untrusted sender.");
    return fn(...args);
  });
}

const isId = (value: unknown): value is string => typeof value === "string" && ID_RE.test(value);

/** Bring the main window forward, on a chat or a screen when one is given. */
function openRaven(target?: { chatId?: string; view?: string }): void {
  if (!win || win.isDestroyed()) win = createWindow();
  const w = win;
  const go = () => {
    if (w.isMinimized()) w.restore();
    w.show();
    w.focus();
    if (target) w.webContents.send("raven:open", target);
  };
  if (w.webContents.isLoading()) w.webContents.once("did-finish-load", go);
  else go();
}

/** Raven's own window is in front and reaches the top centre, where the notch would cover its tabs. */
function windowBehindNotch(): boolean {
  if (!win || win.isDestroyed() || !win.isVisible() || !win.isFocused()) return false;
  const area = screen.getPrimaryDisplay().bounds;
  const b = win.getBounds();
  const middle = area.x + area.width / 2;
  return b.y < area.y + 40 && b.y + b.height > area.y && b.x < middle + 170 && b.x + b.width > middle - 170;
}

/** The notch follows its setting. The smoke test drives the main window only. */
function syncNotch(on: boolean): void {
  if (on && (!process.env.RAVEN_SMOKE || process.env.RAVEN_NOTCH_CAPTURE)) showNotch(NOTCH_INDEX, lockDown);
  else closeNotch();
}

function registerIpc(): void {
  handle("raven:status", async () => {
    const result = await serviceRequest<ServiceStatus>("GET", "/status");
    if (result.ok && result.data.preferences) {
      result.data.shortcutAvailable = setShortcut(result.data.preferences.shortcut);
      syncNotch(result.data.preferences.notch);
    }
    return result;
  });
  handle("raven:clearMarks", () => serviceRequest("POST", "/overlay/clear"));
  handle("raven:preferences", async (value) => {
    const result = await serviceRequest<Preferences>("POST", "/settings/agent", value);
    if (result.ok) {
      setShortcut(result.data.shortcut);
      syncNotch(result.data.notch);
    }
    return result;
  });
  handle("raven:overview", async () => {
    const result = await serviceRequest<Record<string, unknown>>("GET", "/overview");
    return result.ok ? { ...result, data: { ...result.data, behind_notch: windowBehindNotch() } } : result;
  });
  handle("raven:lastScreen", () => serviceRequest("GET", "/screen/last"));
  handle("raven:listApps", () => serviceRequest("GET", "/apps"));
  handle("raven:saveAgent", async (agentId, value) => {
    if (agentId !== null && !isId(agentId)) return invalid("Bad agent id.");
    return serviceRequest("POST", agentId ? `/agents/${agentId}` : "/agents", value);
  });
  handle("raven:deleteAgent", async (agentId) => {
    if (!isId(agentId)) return invalid("Bad agent id.");
    return serviceRequest("POST", `/agents/${agentId}/delete`);
  });
  handle("raven:runFirst", async (taskId) => {
    if (!isId(taskId)) return invalid("Bad task id.");
    return serviceRequest("POST", `/tasks/${taskId}/first`);
  });
  handle("raven:placeTask", async (taskId, position) => {
    if (!isId(taskId)) return invalid("Bad task id.");
    if (!Number.isInteger(position) || (position as number) < 1 || (position as number) > 100) return invalid("Bad place in line.");
    return serviceRequest("POST", `/tasks/${taskId}/place`, { position });
  });
  handle("raven:taskSteps", async (taskId) => {
    if (!isId(taskId)) return invalid("Bad task id.");
    return serviceRequest("GET", `/tasks/${taskId}/steps`);
  });
  handle("raven:finishedWork", () => serviceRequest("GET", "/work/finished"));
  handle("raven:skipStep", async (taskId) => {
    if (!isId(taskId)) return invalid("Bad task id.");
    return serviceRequest("POST", `/tasks/${taskId}/skip`);
  });
  handle("raven:chatFiles", async (chatId) => {
    if (!isId(chatId)) return invalid("Bad chat id.");
    return serviceRequest("GET", `/chats/${chatId}/files`);
  });
  handle("raven:removeFile", async (fileId) => {
    if (!isId(fileId)) return invalid("Bad file id.");
    return serviceRequest("POST", `/files/${fileId}/remove`);
  });
  handle("raven:attachFile", async (chatId, path) => {
    // The path comes from a drop or the file dialog; the service checks the file and reads it on this PC.
    if (!isId(chatId)) return invalid("Bad chat id.");
    if (typeof path !== "string" || !path || path.length > 1024) return invalid("Choose a file on this PC.");
    return serviceRequest("POST", `/chats/${chatId}/files`, { path });
  });
  handle("raven:chooseFile", async () => {
    const options = { title: "Give Raven a file", properties: ["openFile" as const],
      filters: [{ name: "Word, PDF or Excel", extensions: ATTACHMENTS }] };
    const from = BrowserWindow.getFocusedWindow();
    const result = from ? await dialog.showOpenDialog(from, options) : await dialog.showOpenDialog(options);
    return { ok: true, data: result.canceled ? null : result.filePaths[0] ?? null };
  });
  handle("raven:openRaven", async (chatId, view) => {
    if (chatId !== undefined && chatId !== null && !isId(chatId)) return invalid("Bad chat id.");
    if (view !== undefined && view !== "agents") return invalid("Bad view.");
    openRaven(chatId || view ? { chatId: chatId ? chatId as string : undefined, view: view as string | undefined } : undefined);
    return { ok: true, data: null };
  });
  handle("raven:notchShape", async (value) => {
    const v = value as { width?: unknown; height?: unknown; driving?: unknown };
    const fits = (n: unknown, max: number): n is number => typeof n === "number" && n >= 1 && n <= max;
    if (!v || !fits(v.width, 720) || !fits(v.height, 260)) return invalid("Bad notch shape.");
    setShape({ width: v.width, height: v.height, driving: v.driving === true });
    return { ok: true, data: null };
  });
  handle("raven:liveScreen", () => serviceRequest("GET", "/screen/live"));
  handle("raven:listChats", () => serviceRequest<ChatSummary[]>("GET", "/chats"));
  handle("raven:createChat", async (agentId) => {
    if (agentId !== undefined && agentId !== null && !isId(agentId)) return invalid("Bad agent id.");
    return serviceRequest<ChatSummary>("POST", "/chats", agentId ? { agent_id: agentId } : {});
  });
  handle("raven:getChat", async (chatId) => {
    if (typeof chatId !== "string" || !ID_RE.test(chatId)) return invalid("Bad chat id.");
    return serviceRequest("GET", `/chats/${chatId}`);
  });
  handle("raven:sendMessage", async (chatId, text, mode = "act") => {
    if (typeof chatId !== "string" || !ID_RE.test(chatId)) return invalid("Bad chat id.");
    if (typeof text !== "string" || text.trim().length === 0 || text.length > MAX_TEXT) {
      return invalid(`Message must be 1–${MAX_TEXT} characters.`);
    }
    if (mode !== "act" && mode !== "desktop") return invalid("Bad request mode.");
    return serviceRequest<TaskState>("POST", `/chats/${chatId}/messages`, { text, mode, wait: false });
  });
  handle("raven:getTask", async (taskId) => {
    if (typeof taskId !== "string" || !ID_RE.test(taskId)) return invalid("Bad task id.");
    const r = await serviceRequest<Record<string, unknown>>("GET", `/tasks/${taskId}`);
    if (!r.ok) return r;
    const { checkpoints: _audit, ...task } = r.data; // the renderer needs status, reason and result only
    return { ok: true, data: task };
  });
  handle("raven:taskEvents", async (taskId, after) => {
    if (typeof taskId !== "string" || !ID_RE.test(taskId)) return invalid("Bad task id.");
    if (!Number.isInteger(after) || (after as number) < 0) return invalid("Bad cursor.");
    return serviceRequest("GET", `/events?task_id=${taskId}&after=${after}`);
  });
  handle("raven:steerTask", async (taskId, text) => {
    if (typeof taskId !== "string" || !ID_RE.test(taskId)) return invalid("Bad task id.");
    if (typeof text !== "string" || !text.trim() || text.length > MAX_TEXT) return invalid("Bad instruction.");
    return serviceRequest("POST", `/tasks/${taskId}/steer`, { text });
  });
  handle("raven:controlTask", async (taskId, action) => {
    if (typeof taskId !== "string" || !ID_RE.test(taskId)) return invalid("Bad task id.");
    if (action !== "pause" && action !== "cancel" && action !== "resume") return invalid("Bad action.");
    return serviceRequest("POST", `/tasks/${taskId}/${action}${action === "resume" ? "?wait=false" : ""}`);
  });
  handle("raven:openrouter", async (action, key) => {
    if (action === "get") return serviceRequest("GET", "/settings/openrouter");
    if (action === "remove") return serviceRequest("POST", "/settings/openrouter-key/remove");
    if (action !== "set" || typeof key !== "string" || key.length < 20 || key.length > 400) return invalid("Bad key.");
    return serviceRequest("POST", "/settings/openrouter-key", { key: key.trim() });
  });
  handle("raven:chooseModel", async (provider) =>
    provider === "openai" || provider === "gemini" ? serviceRequest("POST", "/settings/model", { provider }) : invalid("Bad model."));
  handle("raven:openaiKey", async (action, key) => {
    // The key passes straight to the local service, which checks it with OpenAI and keeps it in Credential Manager.
    if (action === "remove") return serviceRequest("POST", "/settings/openai-key/remove");
    if (action !== "set" || typeof key !== "string" || key.length < 20 || key.length > 400) return invalid("Bad key.");
    return serviceRequest("POST", "/settings/openai-key", { key: key.trim() });
  });
  handle("raven:voice", async (action, chatId, mode) => {
    // Speech is captured and transcribed by the local service; only its status text comes back here.
    if (action === "status") return serviceRequest("GET", "/voice");
    if (action === "stop") return serviceRequest("POST", "/voice/stop");
    if (action !== "start") return invalid("Bad voice action.");
    if (typeof chatId !== "string" || !ID_RE.test(chatId)) return invalid("Bad chat id.");
    if (mode !== "act" && mode !== "desktop") return invalid("Bad request mode.");
    return serviceRequest("POST", "/voice/start", { chat_id: chatId, mode });
  });
  handle("raven:voiceModel", async (action) => {
    // D094: the service downloads the speech model itself; the user starts it here.
    if (action === "get") return serviceRequest("GET", "/voice/model");
    if (action !== "download" && action !== "cancel") return invalid("Bad speech model action.");
    return serviceRequest("POST", `/voice/model/${action}`);
  });
  handle("raven:approveTask", async (taskId, decision) => {
    if (typeof taskId !== "string" || !ID_RE.test(taskId)) return invalid("Bad task id.");
    if (decision !== "approve" && decision !== "deny") return invalid("Bad decision.");
    return serviceRequest("POST", `/tasks/${taskId}/approval`, { decision });
  });
  handle("raven:chatTasks", async (chatId) => {
    if (typeof chatId !== "string" || !ID_RE.test(chatId)) return invalid("Bad chat id.");
    return serviceRequest("GET", `/chats/${chatId}/tasks`);
  });
  handle("raven:listDocuments", async (chatId) => {
    if (typeof chatId !== "string" || !ID_RE.test(chatId)) return invalid("Bad chat id.");
    return serviceRequest("GET", `/chats/${chatId}/documents`);
  });
  handle("raven:getFootage", async (chatId) => {
    if (typeof chatId !== "string" || !ID_RE.test(chatId)) return invalid("Bad chat id.");
    return serviceRequest("GET", `/chats/${chatId}/footage`);
  });
  handle("raven:attachFootage", async (chatId) => {
    if (typeof chatId !== "string" || !ID_RE.test(chatId) || !win) return invalid("Open a chat before attaching footage.");
    const result = await dialog.showOpenDialog(win, { title: "Attach a footage folder", properties: ["openDirectory"] });
    if (result.canceled || !result.filePaths[0]) return { ok: true, data: null };
    return serviceRequest("POST", `/chats/${chatId}/footage`, { path: result.filePaths[0] });
  });
  handle("raven:importAfterEffects", async (chatId) => {
    if (typeof chatId !== "string" || !ID_RE.test(chatId) || !win) return invalid("Open a chat before importing.");
    const result = await dialog.showOpenDialog(win, {
      title: "Import an After Effects project",
      properties: ["openFile"],
      filters: [{ name: "After Effects Project", extensions: ["aep"] }],
    });
    if (result.canceled) return { ok: true, data: null };
    const file = result.filePaths[0];
    if (!file?.toLowerCase().endsWith(".aep")) return invalid("Choose a local .aep project.");
    try {
      const body = await openAsBlob(file, { type: "application/octet-stream" });
      if (body.size > MAX_AEP_BYTES) return invalid("The AEP must be at most 64 MiB.");
      const name = encodeURIComponent(basename(file));
      return serviceRequest("POST", `/chats/${chatId}/after-effects?filename=${name}`, body);
    } catch {
      return invalid("Raven could not read the selected project.");
    }
  });
  handle("raven:getDocument", async (docId, version) => {
    const r = await fetchDocument(docId, version);
    if (!r.ok) return r;
    const { abs_path: _hidden, render_abs_path: _renderHidden, ...rest } = r.data;
    return { ok: true, data: rest };
  });
  // Model replies are untrusted. Explorer can only reveal a known Raven export under Models.
  handle("raven:showAsset", async (value, action) => {
    if (action !== "folder" && action !== "preview") return invalid("Unknown action.");
    if (typeof value !== "string" || value.length > 512) return invalid("Invalid file name.");
    const root = join(app.getPath("home"), "Documents", "Raven", "Models");
    const path = value.replaceAll("/", sep);
    const tail = path.slice(root.length + 1);
    if (!path.startsWith(root + sep) || !/^[\w-]{1,56}-[a-f0-9]{10}\\(?:model\.(?:blend|glb)|preview\.png)$/.test(tail))
      return invalid("This file is outside Raven’s models folder.");
    try {
      const stat = await lstat(path);
      if (!stat.isFile() || await realpath(path) !== join(await realpath(root), tail))
        return invalid("Raven can only reveal the original file.");
      if (action === "preview") {
        if (basename(path) !== "preview.png" || stat.size > 8 * 1024 * 1024)
          return invalid("Only local model previews up to 8 MB are supported.");
        return { ok: true, data: "data:image/png;base64," + (await readFile(path)).toString("base64") };
      }
      shell.showItemInFolder(path);
      return { ok: true, data: null };
    } catch {
      return invalid("File unavailable. It may have been moved.");
    }
  });
  handle("raven:openDocument", async (docId, version, how) => {
    const r = await fetchDocument(docId, version);
    if (!r.ok) return r;
    if (how !== undefined && how !== "app" && how !== "folder" && how !== "render") return invalid("Bad open action.");
    const video = how === "render";
    const file = video ? r.data.render_abs_path : r.data.abs_path;
    if (!file || (video && r.data.format !== "aep")) return invalid("This artifact has no rendered video.");
    const path = resolve(file);
    const root = resolve(dataDir(), "artifacts") + sep;
    const extension = video ? ".mp4" : `.${r.data.format ?? "docx"}`;
    if (!path.startsWith(root) || !path.toLowerCase().endsWith(extension)) return invalid("Invalid Raven artifact.");
    if (!(video ? r.data.render_ok : r.data.file_ok)) {
      return { ok: false, error: { code: "file_changed", message: "The saved file is missing or was changed outside Raven.", retryable: false } };
    }
    if (how === "folder") {
      shell.showItemInFolder(path);
      return { ok: true, data: { opened: true } };
    }
    const problem = await shell.openPath(path);
    return problem
      ? { ok: false, error: { code: "open_failed", message: `Windows could not open the file: ${problem}`, retryable: false } }
      : { ok: true, data: { opened: true } };
  });
}

let shortcut = "off";

function setShortcut(next: string): boolean {
  if (process.env.RAVEN_SMOKE || next === shortcut) return true;
  if (!["Control+Alt+R", "Control+Shift+Space", "Alt+Space", "off"].includes(next)) return false;
  if (shortcut !== "off") globalShortcut.unregister(shortcut);
  shortcut = "off";
  if (next === "off") return true;
  const registered = globalShortcut.register(next, () => {
    if (openNotch()) return; // with the notch off, the shortcut shows or hides the window as before
    if (win?.isFocused()) win.minimize();
    else openRaven();
  });
  if (registered) shortcut = next;
  return registered;
}

/** No in-app navigation or new windows: both pages are fixed local bundles. */
function lockDown(w: BrowserWindow): void {
  w.webContents.on("will-navigate", (e) => e.preventDefault());
  w.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
}

function createWindow(): BrowserWindow {
  const w = new BrowserWindow({
    width: 1180,
    height: 760,
    minWidth: 460,
    minHeight: 400,
    title: "Raven",
    backgroundColor: "#0e0f11",
    ...(process.platform === "win32" ? {
      titleBarStyle: "hidden" as const,
      titleBarOverlay: { color: "#0e0f11", symbolColor: "#a9acb5", height: 51 },
    } : {}),
    autoHideMenuBar: true, // no File/Edit/View bar; Alt still shows it
    icon: join(__dirname, "..", "build", "icon.png"),
    show: false,
    webPreferences: {
      preload: join(__dirname, "preload.cjs"),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      webSecurity: true,
      spellcheck: false,
    },
  });
  lockDown(w);
  w.on("close", (e) => {
    // Raven stays in the notch and the tray, so its tasks go on. Quit is in the tray menu.
    if (quitting || !tray) return;
    e.preventDefault();
    w.hide();
  });
  w.once("ready-to-show", () => {
    if (!process.env.RAVEN_SMOKE) w.show();
  });
  void w.loadFile(RENDERER_INDEX);
  return w;
}

// One Raven at a time: a second start shows the first. Test runs with their own data folder are left alone.
const single = !!process.env.RAVEN_SMOKE || !!process.env.RAVEN_DATA_DIR || app.requestSingleInstanceLock();
if (!single) app.exit(0);
app.on("second-instance", () => openRaven());

void app.whenReady().then(() => {
  if (!single) return;
  // Microphone capture belongs to the local service.
  session.defaultSession.setPermissionRequestHandler((_wc, _perm, cb) => cb(false));
  registerIpc();
  // Installed app: start the bundled service (resources\raven-agent). Dev runs use scripts\dev.ps1 instead.
  const bundled = app.isPackaged ? join(process.resourcesPath, "raven-agent", "raven-agent.exe") : null;
  void ensureService(process.env.RAVEN_SERVICE_EXE ?? bundled);
  win = createWindow();
  if (process.env.RAVEN_SMOKE) {
    void import("./smoke").then((m) => m.runSmoke(win!));
  } else {
    tray = new Tray(join(__dirname, "..", "build", "icon.png"));
    tray.setToolTip("Raven");
    tray.setContextMenu(Menu.buildFromTemplate([
      { label: "Open Raven", click: () => openRaven() },
      { label: "Quit Raven", click: () => app.quit() },
    ]));
    tray.on("click", () => openRaven());
  }
  app.on("activate", () => {
    openRaven();
  });
});

let closing = false;
app.on("before-quit", (event) => {
  quitting = true;
  if (closing || process.env.RAVEN_SMOKE) return;
  event.preventDefault();
  closing = true;
  closeNotch();
  void endSession().finally(() => app.quit());
});

app.on("will-quit", () => {
  globalShortcut.unregisterAll();
  stopService();
});

app.on("window-all-closed", () => {
  // Closing the main window only hides it, so this happens when Raven is quitting or has no tray icon.
  app.quit();
});
