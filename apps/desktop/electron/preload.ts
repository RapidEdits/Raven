// Minimal, validated bridge. The renderer never receives the service token or Node APIs.
import { contextBridge, ipcRenderer, webUtils } from "electron";

/** Listen to one main-process event; the returned function stops listening. */
function on(channel: string, fn: (value: unknown) => void): () => void {
  const listener = (_e: unknown, value: unknown) => fn(value);
  ipcRenderer.on(channel, listener);
  return () => { ipcRenderer.removeListener(channel, listener); };
}

const api = {
  preferences: (value: unknown) => ipcRenderer.invoke("raven:preferences", value),
  liveScreen: () => ipcRenderer.invoke("raven:liveScreen"),
  clearMarks: () => ipcRenderer.invoke("raven:clearMarks"),
  status: () => ipcRenderer.invoke("raven:status"),
  listChats: () => ipcRenderer.invoke("raven:listChats"),
  createChat: (agentId?: string | null) => ipcRenderer.invoke("raven:createChat", agentId),
  getChat: (chatId: string) => ipcRenderer.invoke("raven:getChat", chatId),
  sendMessage: (chatId: string, text: string, mode: "act" | "desktop" = "act") => ipcRenderer.invoke("raven:sendMessage", chatId, text, mode),
  getTask: (taskId: string) => ipcRenderer.invoke("raven:getTask", taskId),
  taskEvents: (taskId: string, after: number) => ipcRenderer.invoke("raven:taskEvents", taskId, after),
  steerTask: (taskId: string, text: string) => ipcRenderer.invoke("raven:steerTask", taskId, text),
  controlTask: (taskId: string, action: "pause" | "cancel" | "resume") => ipcRenderer.invoke("raven:controlTask", taskId, action),
  approveTask: (taskId: string, decision: "approve" | "deny") => ipcRenderer.invoke("raven:approveTask", taskId, decision),
  chatTasks: (chatId: string) => ipcRenderer.invoke("raven:chatTasks", chatId),
  listDocuments: (chatId: string) => ipcRenderer.invoke("raven:listDocuments", chatId),
  importAfterEffects: (chatId: string) => ipcRenderer.invoke("raven:importAfterEffects", chatId),
  attachFootage: (chatId: string) => ipcRenderer.invoke("raven:attachFootage", chatId),
  getFootage: (chatId: string) => ipcRenderer.invoke("raven:getFootage", chatId),
  getDocument: (docId: string, version?: number) => ipcRenderer.invoke("raven:getDocument", docId, version),
  voice: (action: "start" | "stop" | "status", chatId?: string, mode?: "act" | "desktop") =>
    ipcRenderer.invoke("raven:voice", action, chatId, mode),
  voiceModel: (action: "get" | "download" | "cancel") => ipcRenderer.invoke("raven:voiceModel", action),
  showAsset: (path: string, action: "folder" | "preview") => ipcRenderer.invoke("raven:showAsset", path, action),
  openDocument: (docId: string, version?: number, how?: "app" | "folder" | "render") =>
    ipcRenderer.invoke("raven:openDocument", docId, version, how),
  overview: () => ipcRenderer.invoke("raven:overview"),
  lastScreen: () => ipcRenderer.invoke("raven:lastScreen"),
  listApps: () => ipcRenderer.invoke("raven:listApps"),
  saveAgent: (agentId: string | null, value: unknown) => ipcRenderer.invoke("raven:saveAgent", agentId, value),
  deleteAgent: (agentId: string) => ipcRenderer.invoke("raven:deleteAgent", agentId),
  runFirst: (taskId: string) => ipcRenderer.invoke("raven:runFirst", taskId),
  placeTask: (taskId: string, position: number) => ipcRenderer.invoke("raven:placeTask", taskId, position),
  taskSteps: (taskId: string) => ipcRenderer.invoke("raven:taskSteps", taskId),
  finishedWork: () => ipcRenderer.invoke("raven:finishedWork"),
  skipStep: (taskId: string) => ipcRenderer.invoke("raven:skipStep", taskId),
  chatFiles: (chatId: string) => ipcRenderer.invoke("raven:chatFiles", chatId),
  chooseFile: () => ipcRenderer.invoke("raven:chooseFile"),
  attachFile: (chatId: string, path: string) => ipcRenderer.invoke("raven:attachFile", chatId, path),
  removeFile: (fileId: string) => ipcRenderer.invoke("raven:removeFile", fileId),
  pathOf: (file: File) => webUtils.getPathForFile(file),
  openRaven: (chatId?: string | null, view?: "agents") => ipcRenderer.invoke("raven:openRaven", chatId, view),
  onOpen: (fn: (target: unknown) => void) => on("raven:open", fn),
  notchShape: (shape: unknown) => ipcRenderer.invoke("raven:notchShape", shape),
  onNotchHover: (fn: (inside: unknown) => void) => on("raven:notchHover", fn),
  onNotchOpen: (fn: () => void) => on("raven:notchOpen", fn),
  openrouter: (action: "get" | "set" | "remove", key?: string) => ipcRenderer.invoke("raven:openrouter", action, key),
  chooseModel: (provider: "openai" | "gemini") => ipcRenderer.invoke("raven:chooseModel", provider),
  openaiKey: (action: "set" | "remove", key?: string) => ipcRenderer.invoke("raven:openaiKey", action, key),
};

contextBridge.exposeInMainWorld("raven", Object.freeze(api));
