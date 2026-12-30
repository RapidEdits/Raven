import type { ChatMessage, ChatSummary, ErrorBody, TaskState } from "../../../../packages/contracts/src/index";

export type Result<T> = { ok: true; data: T } | { ok: false; error: ErrorBody };

export interface Preferences {
  speed: "balanced" | "fast" | "deliberate";
  shortcut: string;
  instructions: string;
  vision: boolean;
  /** PC tasks use one open live connection instead of a request per step. */
  live: boolean;
  notch: boolean;
}

/** A saved way of working. null / "Any agent" is built in and uses the general settings. */
export interface AgentValues {
  name: string;
  instructions: string;
  apps: string[];
  speed: Preferences["speed"];
  use_pc: boolean;
  use_chrome: boolean;
  read_files: boolean;
  background: boolean;
}
export interface Agent extends AgentValues { id: string }

export type WorkState = "needs_you" | "using_pc" | "waiting" | "background" | "paused";
export interface Work {
  id: string;
  chat_id: string;
  agent_id: string | null;
  agent_name: string | null;
  goal: string;
  mode: "act" | "desktop";
  state: WorkState;
  updated_at: string;
  label: string | null;
  elapsed_s: number | null;
  /** Place in line for the PC, from 1. */
  position: number | null;
  waiting: NonNullable<TaskInfo["result"]>["waiting"] | null;
  steps: number;
  /** Steps that didn't work the first time. */
  missed: number;
  /** Work is really being done now: not queued, paused or waiting. */
  moving: boolean;
}
export interface Finished {
  id: string;
  chat_id: string;
  agent_id: string | null;
  agent_name: string | null;
  goal: string;
  status: "completed" | "failed";
  finished_at: string;
  seconds: number;
  text: string | null;
  files: number;
}
export interface TaskSteps {
  id: string;
  chat_id: string;
  goal: string;
  status: TaskState["status"];
  reason: string | null;
  agent_name: string | null;
  seconds: number;
  steps: { at: string; text: string; note: string | null; state: "done" | "missed" | "waiting" | "you" }[];
}
export interface Overview {
  tasks: Work[];
  last: { id: string; chat_id: string; agent_name: string | null; goal: string; status: "completed" | "failed";
    finished_at: string; text: string | null; artifacts: { id: string; version: number; title: string }[] } | null;
  agents: Agent[];
  /** null: Raven itself is in front, so nothing is known about the app behind it. */
  front_fills_screen: boolean | null;
  behind_notch: boolean;
}
export interface AttachedFile { id: string; name: string; kind: "docx" | "pdf" | "xlsx" }

/** GET /chats adds the agent and the latest task to the shared summary. */
export interface Chat extends ChatSummary {
  agent_id?: string | null;
  agent_name?: string | null;
  status?: TaskState["status"] | null;
  status_reason?: string | null;
}

export interface ServiceStatus {
  preferences?: Preferences;
  /** Screen sharing is allowed and a Gemini key is saved. */
  live_ready?: boolean;
  free_vision?: boolean;
  screen_vision?: boolean;
  shortcutAvailable?: boolean;
  provider: string;
  model: string | null;
  primary_model?: string | null;
  simulated: boolean;
  ready: boolean;
  problem: string | null;
  desktop_control?: boolean;
  browser?: { connected: boolean; host_connected: boolean; extension_version: string | null };
  /** D078: whether an OpenAI key is saved and the model it unlocked. The key itself never reaches the app. */
  openai?: { configured: boolean; model: string | null };
  openrouter?: { configured: boolean };
  /** D102: the models to switch between in Settings, and the one picked. */
  model_choice?: "openai" | "gemini" | null;
  models?: { provider: "openai" | "gemini"; model: string | null; ready: boolean }[];
}

/** D089: the free models Raven uses, and the daily allowance they share. */
export interface OpenRouterInfo {
  configured: boolean;
  rejected?: boolean;
  today: { used: number; limit: number; remaining: number } | null;
  models: { id: string; name: string; sees: boolean; data: string; offered: boolean }[];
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
  mode?: "act" | "desktop";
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
      summary?: string; kind?: string; key?: string; hint?: string;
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

export interface ChatDetail extends Chat {
  messages: ChatMessage[];
}

export interface VoiceStatus {
  listening: boolean;
  opening: boolean;
  /** Loudness of the microphone now, 0-1. */
  level?: number;
  loading: boolean;
  error: string | null;
  mode: "act" | "desktop" | null;
  chat_id: string | null;
  partial: string;
  task_id: string | null;
}

/** D094: the speech model on this PC, a better one it could use, and a running download. Sizes are in bytes. */
export interface VoiceModelStatus {
  ready: boolean;
  name: string | null;
  on_gpu: boolean;
  offer: { name: string; title: string; bytes: number } | null;
  downloading: boolean;
  done: number;
  total: number;
  error: string | null;
}

declare global {
  interface Window {
    raven: {
      preferences(value: Preferences): Promise<Result<Preferences>>;
      showAsset(path: string, action: "folder" | "preview"): Promise<Result<string | null>>;
      clearMarks(): Promise<Result<unknown>>;
      liveScreen(): Promise<Result<{ frame: string | null; looked_s: number | null; task_id?: string | null }>>;
      status(): Promise<Result<ServiceStatus>>;
      listChats(): Promise<Result<Chat[]>>;
      createChat(agentId?: string | null): Promise<Result<Chat>>;
      getChat(chatId: string): Promise<Result<ChatDetail>>;
      sendMessage(chatId: string, text: string, mode?: "act" | "desktop"): Promise<Result<TaskState>>;
      getTask(taskId: string): Promise<Result<TaskInfo>>;
      taskEvents(taskId: string, after: number): Promise<Result<{ events: TaskEvent[]; last_seq: number }>>;
      steerTask(taskId: string, text: string): Promise<Result<TaskState>>;
      controlTask(taskId: string, action: "pause" | "cancel" | "resume"): Promise<Result<unknown>>;
      approveTask(taskId: string, decision: "approve" | "deny"): Promise<Result<unknown>>;
      chatTasks(chatId: string): Promise<Result<TaskState[]>>;
      listDocuments(chatId: string): Promise<Result<DocumentSummary[]>>;
      importAfterEffects(chatId: string): Promise<Result<{ id: string; title: string; version: number } | null>>;
      attachFootage(chatId: string): Promise<Result<{ name: string; count: number } | null>>;
      getFootage(chatId: string): Promise<Result<{ name: string; count: number } | null>>;
      getDocument(docId: string, version?: number): Promise<Result<DocumentDetail>>;
      voice(action: "start" | "stop" | "status", chatId?: string, mode?: "act" | "desktop"): Promise<Result<VoiceStatus>>;
      voiceModel(action: "get" | "download" | "cancel"): Promise<Result<VoiceModelStatus>>;
      openDocument(docId: string, version?: number, how?: "app" | "folder" | "render"): Promise<Result<{ opened: boolean }>>;
      overview(): Promise<Result<Overview>>;
      lastScreen(): Promise<Result<{ frame: string; task_id: string; at: string } | null>>;
      listApps(): Promise<Result<string[]>>;
      saveAgent(agentId: string | null, value: AgentValues): Promise<Result<Agent>>;
      deleteAgent(agentId: string): Promise<Result<unknown>>;
      runFirst(taskId: string): Promise<Result<unknown>>;
      placeTask(taskId: string, position: number): Promise<Result<unknown>>;
      taskSteps(taskId: string): Promise<Result<TaskSteps>>;
      finishedWork(): Promise<Result<Finished[]>>;
      skipStep(taskId: string): Promise<Result<unknown>>;
      chatFiles(chatId: string): Promise<Result<AttachedFile[]>>;
      chooseFile(): Promise<Result<string | null>>;
      attachFile(chatId: string, path: string): Promise<Result<AttachedFile>>;
      removeFile(fileId: string): Promise<Result<unknown>>;
      pathOf(file: File): string;
      openRaven(chatId?: string | null, view?: "agents"): Promise<Result<null>>;
      onOpen(fn: (target: { chatId?: string; view?: string }) => void): () => void;
      notchShape(shape: { width: number; height: number; driving: boolean }): Promise<Result<null>>;
      onNotchHover(fn: (inside: boolean) => void): () => void;
      onNotchOpen(fn: () => void): () => void;
      openrouter(action: "get" | "set" | "remove", key?: string): Promise<Result<OpenRouterInfo>>;
      chooseModel(provider: "openai" | "gemini"): Promise<Result<{ provider: string | null; model: string | null; problem: string | null }>>;
      openaiKey(action: "set" | "remove", key?: string): Promise<Result<{ model?: string; provider: string | null; problem?: string | null }>>;
    };
  }
}
