// Electron main process: window lifecycle, validated IPC, service access.
import { app, BrowserWindow, dialog, ipcMain, session, shell, type IpcMainInvokeEvent } from "electron";
import { openAsBlob } from "node:fs";
import { basename, join, resolve, sep } from "node:path";
import { pathToFileURL } from "node:url";
import { dataDir, ensureService, serviceRequest, stopService, type Result } from "./service";
import type { ChatSummary, TaskState } from "../../../packages/contracts/src/index";

const ID_RE = /^[A-Za-z0-9_-]{1,64}$/;
const MAX_TEXT = 8000;
const MAX_AEP_BYTES = 64 * 1024 * 1024;
const RENDERER_INDEX = join(__dirname, "..", "dist", "renderer", "index.html");
const RENDERER_URL = pathToFileURL(RENDERER_INDEX).href;

let win: BrowserWindow | null = null;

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
  return e.senderFrame?.url === RENDERER_URL;
}

function handle(channel: string, fn: (...args: unknown[]) => Promise<Result<unknown>>): void {
  ipcMain.handle(channel, async (e, ...args) => {
    if (!trustedSender(e)) return invalid("Untrusted sender.");
    return fn(...args);
  });
}

function registerIpc(): void {
  handle("raven:status", () => serviceRequest("GET", "/status"));
  handle("raven:listChats", () => serviceRequest<ChatSummary[]>("GET", "/chats"));
  handle("raven:createChat", async (title) => {
    if (title !== undefined && (typeof title !== "string" || title.length > 200)) return invalid("Bad title.");
    return serviceRequest<ChatSummary>("POST", "/chats", title ? { title } : {});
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
  handle("raven:controlTask", async (taskId, action) => {
    if (typeof taskId !== "string" || !ID_RE.test(taskId)) return invalid("Bad task id.");
    if (action !== "pause" && action !== "cancel" && action !== "resume") return invalid("Bad action.");
    return serviceRequest("POST", `/tasks/${taskId}/${action}${action === "resume" ? "?wait=false" : ""}`);
  });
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

function createWindow(): BrowserWindow {
  const w = new BrowserWindow({
    width: 1100,
    height: 760,
    minWidth: 720,
    minHeight: 480,
    title: "Raven",
    backgroundColor: "#0f1115",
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
  // No in-app navigation or new windows: the renderer is a fixed local bundle.
  w.webContents.on("will-navigate", (e) => e.preventDefault());
  w.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  w.once("ready-to-show", () => {
    if (!process.env.RAVEN_SMOKE) w.show();
  });
  void w.loadFile(RENDERER_INDEX);
  return w;
}

app.whenReady().then(() => {
  // Deny all permission requests (microphone is requested explicitly in a later milestone).
  session.defaultSession.setPermissionRequestHandler((_wc, _perm, cb) => cb(false));
  registerIpc();
  // Installed app: start the bundled service (resources\raven-agent). Dev runs use scripts\dev.ps1 instead.
  const bundled = app.isPackaged ? join(process.resourcesPath, "raven-agent", "raven-agent.exe") : null;
  void ensureService(process.env.RAVEN_SERVICE_EXE ?? bundled);
  win = createWindow();
  if (process.env.RAVEN_SMOKE) {
    void import("./smoke").then((m) => m.runSmoke(win!));
  }
  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) win = createWindow();
  });
});

app.on("will-quit", stopService);

app.on("window-all-closed", () => {
  // Milestone 1: closing the window quits. Tray + keep-running behaviour arrives with the notch (M7).
  app.quit();
});
