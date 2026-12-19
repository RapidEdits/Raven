// Minimal, validated bridge. The renderer never receives the service token or Node APIs.
import { contextBridge, ipcRenderer } from "electron";

const api = {
  status: () => ipcRenderer.invoke("raven:status"),
  listChats: () => ipcRenderer.invoke("raven:listChats"),
  createChat: (title?: string) => ipcRenderer.invoke("raven:createChat", title),
  getChat: (chatId: string) => ipcRenderer.invoke("raven:getChat", chatId),
  sendMessage: (chatId: string, text: string, mode: "act" | "desktop" = "act") => ipcRenderer.invoke("raven:sendMessage", chatId, text, mode),
  getTask: (taskId: string) => ipcRenderer.invoke("raven:getTask", taskId),
  taskEvents: (taskId: string, after: number) => ipcRenderer.invoke("raven:taskEvents", taskId, after),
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
  openDocument: (docId: string, version?: number, how?: "app" | "folder" | "render") =>
    ipcRenderer.invoke("raven:openDocument", docId, version, how),
  openaiKey: (action: "set" | "remove", key?: string) => ipcRenderer.invoke("raven:openaiKey", action, key),
};

contextBridge.exposeInMainWorld("raven", Object.freeze(api));
