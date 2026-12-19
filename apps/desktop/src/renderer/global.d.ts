import type { ChatMessage, ChatSummary, ErrorBody, TaskState } from "../../../../packages/contracts/src/index";

export type Result<T> = { ok: true; data: T } | { ok: false; error: ErrorBody };

export interface ServiceStatus {
  provider: string;
  model: string | null;
  simulated: boolean;
  ready: boolean;
  problem: string | null;
  desktop_control?: boolean;
  browser?: { connected: boolean; host_connected: boolean; extension_version: string | null };
  /** D078: whether an OpenAI key is saved and the model it unlocked. The key itself never reaches the app. */
  openai?: { configured: boolean; model: string | null };
}

export interface TaskEvent {
  seq: number;
  task_id: string;
  kind: string;
  from_status: string | null;
  to_status: string | null;
  reason: string | null;
  created_at: string;
}

export interface TaskInfo {
  id: string;
  chat_id: string;
  status: TaskState["status"];
  status_reason: string | null;
  resumable: boolean;
  result: {
    message_id?: string;
    browser_steps?: number;
    artifacts?: { id: string; version: number; title: string }[];
    error?: ErrorBody;
    completed_effects?: string[];
    uncertain_effects?: string[];
    note?: string;
    /** Only meaningful while status is "waiting_for_user": it can linger after the task runs again. */
    waiting?: { kind: "approval" | "payment" | "handover"; reason: string; detail?: {
      summary?: string; kind?: string; key?: string;
      /** Approval: the target control and the non-sensitive fields of its form (service data: check types). */
      label?: unknown; role?: unknown; fields?: unknown;
    } | null };
  } | null;
}

export interface DocumentSummary {
  id: string;
  format?: "docx" | "xlsx" | "aep" | "mp4";
  title: string;
  version: number;
  updated_at: string;
  tables: { id: string; title: string | null; columns: string[]; rows: number }[];
}

export interface PreviewCell { text: string; status: "known" | "unknown" | "inferred"; source: number | null; user: boolean }

export interface DocumentDetail {
  id: string;
  format?: "docx" | "xlsx" | "aep" | "mp4";
  title: string;
  version: number;
  current_version: number;
  change_summary: string;
  file_ok: boolean;
  render_ok?: boolean;
  versions: { version: number; change_summary: string; created_at: string }[];
  preview: {
    title: string;
    summary: string | null;
    notes: string | null;
    sources: string[];
    tables: { id: string; title: string | null; columns: string[]; rows: { row_id: string; cells: PreviewCell[] }[]; totals: string[] | null }[];
  };
}

export interface ChatDetail extends ChatSummary {
  messages: ChatMessage[];
}

export interface VoiceStatus {
  listening: boolean;
  chat_id: string | null;
  partial: string;
  task_id: string | null;
}

declare global {
  interface Window {
    raven: {
      status(): Promise<Result<ServiceStatus>>;
      listChats(): Promise<Result<ChatSummary[]>>;
      createChat(title?: string): Promise<Result<ChatSummary>>;
      getChat(chatId: string): Promise<Result<ChatDetail>>;
      sendMessage(chatId: string, text: string, mode?: "act" | "desktop"): Promise<Result<TaskState>>;
      getTask(taskId: string): Promise<Result<TaskInfo>>;
      taskEvents(taskId: string, after: number): Promise<Result<{ events: TaskEvent[]; last_seq: number }>>;
      controlTask(taskId: string, action: "pause" | "cancel" | "resume"): Promise<Result<unknown>>;
      approveTask(taskId: string, decision: "approve" | "deny"): Promise<Result<unknown>>;
      chatTasks(chatId: string): Promise<Result<TaskState[]>>;
      listDocuments(chatId: string): Promise<Result<DocumentSummary[]>>;
      importAfterEffects(chatId: string): Promise<Result<{ id: string; title: string; version: number } | null>>;
      attachFootage(chatId: string): Promise<Result<{ name: string; count: number } | null>>;
      getFootage(chatId: string): Promise<Result<{ name: string; count: number } | null>>;
      getDocument(docId: string, version?: number): Promise<Result<DocumentDetail>>;
      voice(action: "start" | "stop" | "status", chatId?: string, mode?: "act" | "desktop"): Promise<Result<VoiceStatus>>;
      openDocument(docId: string, version?: number, how?: "app" | "folder" | "render"): Promise<Result<{ opened: boolean }>>;
      openaiKey(action: "set" | "remove", key?: string): Promise<Result<{ model?: string; provider: string | null; problem?: string | null }>>;
    };
  }
}
