// TypeScript mirror of packages/contracts/schemas/*.schema.json (canonical).
// Keep in sync; tests in services/agent/tests/test_contracts.py validate the shared examples.

export type ChatMode = "act" | "desktop" | "dictate" | "rewrite";

export interface TaskState {
  task_id: string;
  chat_id: string;
  status: TaskStatus;
  reason: string | null;
  resumable: boolean;
  result?: { completed_effects?: string[]; uncertain_effects?: string[]; note?: string } | null;
}

export interface ChatRequest {
  text: string; // 1..8000 chars
  mode?: ChatMode;
  /** true (default): answer when the task ends or pauses; false: return the task id at once. */
  wait?: boolean;
}

export interface Usage {
  input_tokens: number | null;
  output_tokens: number | null;
}

export interface ChatReply {
  chat_id: string;
  task_id: string;
  message_id: string;
  text: string;
  provider: string;
  model: string;
  /** True when produced by an offline fixture, never a live model. */
  simulated: boolean;
  usage: Usage;
  /** Browser tool calls executed for this reply (0 or absent when the browser was not used). */
  browser_steps?: number;
  /** Documents created or changed by this reply. */
  artifacts?: ArtifactRef[];
}

export interface ArtifactRef {
  id: string;
  version: number;
  title: string;
}

export interface ErrorBody {
  code: string;
  message: string;
  retryable: boolean;
  task_id?: string | null;
}

export interface ErrorEnvelope {
  error: ErrorBody;
}

export type ElementAction = "fill" | "click" | "select" | "expand" | "scroll";

export interface ObservedElement {
  id: string; // e<n>
  parent?: string | null;
  role: string;
  label: string;
  value?: string | null;
  visible: boolean;
  enabled: boolean;
  actions: ElementAction[];
  options?: string[];
  /** Present (true) only on form submit controls; never emitted as false. */
  submit?: boolean;
}

export type OmissionReason =
  | "size_cap"
  | "cross_origin_frame"
  | "closed_shadow_root"
  | "canvas"
  | "virtualised"
  | "hidden"
  | "sensitive";

export interface PageObservation {
  schema_version: "1.0";
  snapshot_id: string;
  tab_id: string;
  frame_id: string;
  document_generation: number;
  url: string;
  title: string;
  elements: ObservedElement[];
  content: {
    headings: string[];
    text?: string[];
    tables: {
      id: string;
      caption?: string | null;
      columns: string[];
      rows: (string | null)[][];
      truncated?: boolean;
    }[];
  };
  completeness: { truncated: boolean; omitted?: { region: string; reason: OmissionReason }[] };
  signals?: {
    payment: { detected: boolean; signals: string[] };
    handover: { detected: boolean; kind?: "sign_in" | "otp" | "captcha" | "terms" | "contact"; reason?: string };
  };
  observed_at: string;
}

export type ActionName =
  | "observe_page"
  | "expand_region"
  | "navigate"
  | "fill_element"
  | "click_element"
  | "select_option"
  | "scroll_page"
  | "extract_table";

export interface ActionRequest {
  task_id: string;
  action_id: string;
  snapshot_id: string;
  tab_id: string;
  action: ActionName;
  target_id?: string | null;
  arguments: Record<string, unknown>;
  /** Set by the service only for a click the user approved; commit-control clicks without it are refused. */
  approved?: boolean;
}

export interface ActionResult {
  action_id: string;
  status: "succeeded" | "failed" | "blocked" | "stale" | "uncertain";
  evidence: Record<string, unknown>;
  next_snapshot_id: string | null;
  error: ErrorBody | null;
}

export type TaskStatus =
  | "queued"
  | "running"
  | "waiting_for_user"
  | "paused"
  | "recovering"
  | "completed"
  | "failed"
  | "cancelled";

export interface Checkpoint {
  task_id: string;
  chat_id: string;
  status: TaskStatus;
  checkpoint_version: number;
  goal: string;
  completed_steps: string[];
  next_step: string | null;
  artifact_refs: string[];
  profile_revision: number;
  uncertain_action_ids: string[];
}

export interface ChatSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  provider: string | null;
  model: string | null;
  simulated: boolean;
  created_at: string;
}
