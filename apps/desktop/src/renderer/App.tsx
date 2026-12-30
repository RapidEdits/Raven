import { useCallback, useEffect, useRef, useState, type DragEvent, type FormEvent, type KeyboardEvent } from "react";
import type { ChatMessage, ErrorBody } from "../../../../packages/contracts/src/index";
import type { AttachedFile, Chat, Overview, ServiceStatus, TaskInfo, VoiceStatus } from "./global";
import { Agents } from "./Agents";
import { ChatRows, History, used } from "./History";
import { DocumentsPanel } from "./Documents";
import { AgentSettings } from "./Preferences";
import { LiveView } from "./LiveView";
import { Icon, RavenMark } from "./Icons";
import { CopyButton, Reply } from "./Reply";
import { SpeechModel } from "./SpeechModel";
import { ask, readSteps, shorten } from "./work";

/** The task the open chat is following: running (live steps), paused / waiting (resumable) or just stopped. */
interface Tracked {
  id: string;
  status: TaskInfo["status"];
  reason: string | null;
  steps: string[];
  lastSeq: number;
  result: TaskInfo["result"];
  mode?: "act" | "desktop";
  from?: number;
  to?: number;
}

type View = "now" | "agents" | "history";

const POLL_MS = 350;
/** How often the app looks for chats and tasks it did not start itself (voice, the notch, the API). */
const WATCH_MS = 3000;

export function App() {
  const [status, setStatus] = useState<ServiceStatus | null>(null);
  const [statusError, setStatusError] = useState<ErrorBody | null>(null);
  const restored = useRef(false);
  const [chats, setChats] = useState<Chat[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [view, setView] = useState<View>("now");
  const [overview, setOverview] = useState<Overview | null>(null);
  const [agentId, setAgentId] = useState<string | null>(null);
  const [files, setFiles] = useState<AttachedFile[]>([]);
  const [chatAgent, setChatAgent] = useState<string | null>(null); // the open chat's agent; agentId is the one picked in the bar
  const filePaths = useRef(new Map<string, string>()); // where files attached in this window came from
  const [finished, setFinished] = useState<{ id: string; steps: number; seconds: number | null; desktop: boolean } | null>(null);
  const [hasFrame, setHasFrame] = useState(false);
  const [noting, setNoting] = useState(false); // typing a change while a task runs
  const [menu, setMenu] = useState(false);
  const [dropping, setDropping] = useState(false);
  const [task, setTask] = useState<Tracked | null>(null);
  const [deciding, setDeciding] = useState(false);
  const [error, setError] = useState<ErrorBody | null>(null);
  const [browserSteps, setBrowserSteps] = useState<{ messageId: string; steps: number } | null>(null);
  const [docChanges, setDocChanges] = useState<{ messageId: string; items: { id: string; version: number; title: string }[] } | null>(null);
  const [docsKey, setDocsKey] = useState(0);
  const [importing, setImporting] = useState(false);
  const [footageCount, setFootageCount] = useState<number | null>(null);
  const [importedId, setImportedId] = useState<string | null>(null);
  const [hasDocs, setHasDocs] = useState(false);
  const [voice, setVoice] = useState<VoiceStatus | null>(null);
  const [voicePending, setVoicePending] = useState<"start" | "stop" | null>(null);
  const [sending, setSending] = useState(false);
  const [controlling, setControlling] = useState(false);
  const [changing, setChanging] = useState(false);
  const [needsSpeech, setNeedsSpeech] = useState(false); // Talk was pressed without a speech model
  const voiceVersion = useRef(0);
  const seenVoiceTask = useRef<string | null>(null);
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const threadEnd = useRef<HTMLDivElement>(null);
  const followToken = useRef(0); // bumping it stops the current follow loop (chat switched, task ended)
  const activeRef = useRef<string | null>(null);
  activeRef.current = activeId;
  const taskRef = useRef<Tracked | null>(null);
  taskRef.current = task;
  const following = useRef<string | null>(null); // the task id a follow loop is polling right now
  const openedAt = useRef(Date.now()); // replies newer than this animate in; history loads still

  const mode = voice?.mode ?? (status?.desktop_control ? "desktop" : "act");

  useEffect(() => {
    setFootageCount(null);
    if (activeId) void window.raven.getFootage(activeId).then((result) => {
      if (activeRef.current === activeId && result.ok) setFootageCount(result.data?.count ?? null);
    }).catch(() => undefined);
  }, [activeId]);

  const refreshStatus = useCallback(async () => {
    const r = await window.raven.status();
    if (r.ok) {
      setStatus(r.data);
      setStatusError(null);
    } else {
      setStatus(null);
      setStatusError(r.error);
    }
  }, []);

  const refreshOverview = useCallback(async () => {
    const r = await window.raven.overview();
    if (r.ok) setOverview(r.data);
  }, []);
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    let off = false;
    const poll = async () => {
      await refreshOverview().catch(() => undefined);
      if (!off) timer = setTimeout(poll, 800);
    };
    void poll();
    return () => { off = true; clearTimeout(timer); };
  }, [refreshOverview]);

  const refreshChats = useCallback(async () => {
    const r = await window.raven.listChats();
    if (r.ok) setChats(r.data);
  }, []);

  useEffect(() => {
    void refreshStatus();
    void refreshChats();
  }, [refreshStatus, refreshChats]);

  useEffect(() => {
    if (!status || restored.current) return;
    restored.current = true;
    const id = localStorage.getItem("raven.runningChat");
    if (!id || activeRef.current) return;
    void window.raven.chatTasks(id).then((tasks) => {
      if (tasks.ok && tasks.data.length && !activeRef.current) void openChat(id);
      else if (tasks.ok && !tasks.data.length) localStorage.removeItem("raven.runningChat");
    });
  }, [status]);

  useEffect(() => {
    if (!activeId) return;
    if (task && ["running", "paused", "waiting_for_user"].includes(task.status)) {
      localStorage.setItem("raven.runningChat", activeId);
    } else if (!changing && localStorage.getItem("raven.runningChat") === activeId) {
      localStorage.removeItem("raven.runningChat");
    }
  }, [task?.status, activeId, changing]);

  useEffect(() => {
    threadEnd.current?.scrollIntoView({ block: "end" });
  }, [messages, task?.lastSeq, task?.status]);

  const reloadMessages = useCallback(async (chatId: string) => {
    const fresh = await window.raven.getChat(chatId);
    if (fresh.ok && activeRef.current === chatId) setMessages(fresh.data.messages);
  }, []);

  /** Follow a task through its event feed (sequence numbers, so nothing is missed) until it stops running. */
  const follow = useCallback(async (chatId: string, taskId: string, startSeq = 0) => {
    const token = ++followToken.current;
    following.current = taskId;
    try {
      await followLoop(chatId, taskId, startSeq, token);
    } finally {
      if (followToken.current === token) following.current = null;
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const followLoop = async (chatId: string, taskId: string, startSeq: number, token: number) => {
    let lastSeq = startSeq;
    for (;;) {
      if (followToken.current !== token) return;
      const ev = await window.raven.taskEvents(taskId, lastSeq);
      if (followToken.current !== token) return;
      if (ev.ok && ev.data.events.length) {
        lastSeq = ev.data.last_seq;
        const times = ev.data.events.map((e) => Date.parse(e.created_at));
        setTask((t) => (t && t.id === taskId ? { ...t, from: t.from ?? times[0], to: times.at(-1) } : t));
        const lines = ev.data.events.filter((e) => e.kind === "step" && e.reason).map((e) => e.reason as string);
        if (lines.length) setTask((t) => (t && t.id === taskId ? { ...t, steps: [...t.steps, ...lines].slice(-80), lastSeq } : t));
      }
      const t = await window.raven.getTask(taskId);
      if (followToken.current !== token) return;
      if (!t.ok) {
        if (t.error.retryable) {
          setStatusError(t.error);
          await new Promise((resolve) => setTimeout(resolve, 1200));
          continue;
        }
        setTask(null);
        setError(t.error);
        return;
      }
      setStatusError(null);
      const info = t.data;
      setTask((cur) => ({ id: taskId, status: info.status, reason: info.status_reason, steps: cur?.id === taskId ? cur.steps : [],
        lastSeq, result: info.result, mode: info.mode, from: cur?.id === taskId ? cur.from : undefined, to: cur?.id === taskId ? cur.to : undefined }));
      if (info.status !== "running" && info.status !== "queued") {
        await reloadMessages(chatId);
        if (followToken.current !== token) return;
        const res = info.result;
        if (info.status === "completed") {
          if (res?.message_id && res.browser_steps) setBrowserSteps({ messageId: res.message_id, steps: res.browser_steps });
          if (res?.message_id && res.artifacts?.length) setDocChanges({ messageId: res.message_id, items: res.artifacts });
          const t = taskRef.current;
          setFinished({ id: taskId, desktop: info.mode === "desktop", steps: readSteps(t?.steps ?? []).reduce((n, step) => n + step.count, 0),
            seconds: t?.from && t.to ? Math.round((t.to - t.from) / 1000) : null });
          setTask(null);
        } else if (info.status === "failed") {
          setError(res?.error ?? { code: "task_failed", message: info.status_reason ?? "The task failed.", retryable: false });
          setTask(null);
        }
        setDocsKey((k) => k + 1);
        void refreshStatus();
        void refreshChats();
        return;
      }
      await new Promise((r) => setTimeout(r, POLL_MS));
    }
  };

  /** Tasks can start outside this window (voice, the notch, the service API). Keep the chat list current and pick up
   *  a task that appeared, changed state or ended in the open chat while nothing here was following it. */
  useEffect(() => {
    let busy = false;
    const timer = setInterval(async () => {
      if (busy) return;
      busy = true;
      try {
        await refreshStatus();
        await refreshChats();
        const chatId = activeRef.current;
        if (!chatId || following.current) return;
        const tasks = await window.raven.chatTasks(chatId);
        if (!tasks.ok || activeRef.current !== chatId || following.current) return;
        const t = tasks.data[0];
        const cur = taskRef.current;
        if (t && (t.status === "running" || t.status === "waiting_for_user" || t.status === "paused")) {
          if (cur?.id === t.task_id && cur.status === t.status && t.status !== "running") return;
          setTask({ id: t.task_id, status: t.status, reason: t.reason, steps: cur?.id === t.task_id ? cur.steps : [],
            lastSeq: cur?.id === t.task_id ? cur.lastSeq : 0, result: cur?.id === t.task_id ? cur.result : null,
            mode: cur?.id === t.task_id ? cur.mode : undefined, from: cur?.id === t.task_id ? cur.from : undefined });
          void follow(chatId, t.task_id, cur?.id === t.task_id ? cur.lastSeq : 0);
        } else if (cur && (cur.status === "waiting_for_user" || cur.status === "paused")) {
          // The task this chat showed as waiting was finished elsewhere: show its reply.
          setTask(null);
          await reloadMessages(chatId);
        }
      } finally {
        busy = false;
      }
    }, WATCH_MS);
    return () => clearInterval(timer);
  }, [follow, refreshChats, refreshStatus, reloadMessages]);

  function clearSession() {
    setFinished(null);
    setHasFrame(false);
    setNoting(false);
    setMenu(false);
    setFiles([]);
  }

  async function openChat(id: string) {
    setChanging(true);
    setView("now");
    clearSession();
    following.current = null;
    followToken.current++;
    setError(null);
    setTask(null);
    const r = await window.raven.getChat(id);
    if (!r.ok) {
      activeRef.current = activeId;
      setChanging(false);
      return setError(r.error);
    }
    setDraft("");
    activeRef.current = id;
    openedAt.current = Date.now();
    setActiveId(id);
    setMessages(r.data.messages);
    setAgentId(r.data.agent_id ?? null);
    setChatAgent(r.data.agent_id ?? null);
    void window.raven.chatFiles(id).then((f) => { if (f.ok && activeRef.current === id) setFiles(f.data); });
    setDocChanges(null);
    setImportedId(null);
    composerRef.current?.focus();
    // A task may be running, paused or waiting in this chat (also after a restart): pick it up.
    const tasks = await window.raven.chatTasks(id);
    setChanging(false);
    if (!tasks.ok) return setError(tasks.error);
    const t = tasks.data[0];
    if (t) {
      setTask({ id: t.task_id, status: t.status, reason: t.reason, steps: [], lastSeq: 0, result: null });
      // A waiting task needs its wait details (kind, summary), which only GET /tasks/{id} carries.
      void follow(id, t.task_id);
    }
  }

  function newChat() {
    followToken.current++;
    following.current = null;
    setView("now");
    clearSession();
    setTask(null);
    setError(null);
    activeRef.current = null;
    setActiveId(null);
    setMessages([]);
    setDraft("");
    setImportedId(null);
    setDocChanges(null);
    setHasDocs(false);
    requestAnimationFrame(() => composerRef.current?.focus());
  }

  async function ensureChat() {
    // A chat belongs to one agent, so choosing another one starts a new chat and takes the shown files along.
    if (activeId && (chatAgent === agentId || running || task?.status === "paused")) return activeId;
    const carried = activeId ? shownFiles.map((f) => filePaths.current.get(f.id)).filter((x) => x !== undefined) : [];
    if (activeId) {
      newChat();
      setDraft(draft);
    }
    const r = await window.raven.createChat(agentId);
    if (!r.ok) {
      setError(r.error);
      return null;
    }
    setChats((c) => [r.data, ...c.filter((chat) => chat.id !== r.data.id)]);
    activeRef.current = r.data.id;
    setActiveId(r.data.id);
    setChatAgent(agentId);
    openedAt.current = Date.now();
    for (const path of carried) if (!(await attachTo(r.data.id, path))) return null;
    return r.data.id;
  }

  async function attachTo(chatId: string, path: string): Promise<boolean> {
    const r = await window.raven.attachFile(chatId, path);
    if (!r.ok) {
      setError(r.error);
      return false;
    }
    filePaths.current.set(r.data.id, path);
    if (activeRef.current === chatId) setFiles((f) => [r.data, ...f.filter((x) => x.name !== r.data.name)]);
    return true;
  }

  // Files of the open chat; with another agent picked, only those that can move to its new chat.
  const shownFiles = chatAgent === agentId ? files : files.filter((f) => filePaths.current.has(f.id));
  const running = task?.status === "running" || task?.status === "queued";
  /** Only what arrives while you watch animates: your message as you send it and Raven's reply. */
  const entering = (m: ChatMessage) => Date.parse(m.created_at) > openedAt.current;
  // Wait details count only while the task is actually waiting: result.waiting can linger once it runs again.
  const waiting = task?.status === "waiting_for_user" ? task.result?.waiting ?? null : null;
  // Wait text comes from model / page data: render strings only.
  const str = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v : null);
  // What the approval covers: the control ("Button: Send") and the form fields next to it. Text only.
  const targetLabel = str(waiting?.detail?.label);
  const targetRole = str(waiting?.detail?.role);
  const approvalTarget = targetLabel
    ? `${targetRole ? `${targetRole.charAt(0).toUpperCase()}${targetRole.slice(1)}: ` : ""}${targetLabel}` : null;
  const rawFields: unknown = waiting?.detail?.fields;
  const approvalFields = (Array.isArray(rawFields) ? rawFields : []).slice(0, 10).flatMap((f: unknown) => {
    const o = f && typeof f === "object" ? (f as { label?: unknown; value?: unknown }) : {};
    return typeof o.label === "string" && typeof o.value === "string" ? [{ label: o.label, value: o.value }] : [];
  });

  async function send(e?: FormEvent) {
    e?.preventDefault();
    const text = draft.trim();
    if (!text || busy || !canStart || task?.status === "waiting_for_user") return;
    setSending(true);
    setError(null);
    try {
      const id = await ensureChat();
      if (!id) return;
      setFinished(null);
      setNoting(false);
      const steering = task && (running || task.status === "paused");
      const r = steering
        ? await window.raven.steerTask(task.id, text)
        : await window.raven.sendMessage(id, text, mode);
      if (!r.ok) {
        setError(r.error);
        if (task) void follow(id, task.id, task.lastSeq);
        return;
      }
      setDraft("");
      setImportedId(null);
      setTask({ id: r.data.task_id, status: "running", reason: null, steps: steering ? task.steps : [],
        lastSeq: steering ? task.lastSeq : 0, result: null });
      void follow(id, r.data.task_id, steering ? task.lastSeq : 0);
      void reloadMessages(id);
      void refreshChats();
      composerRef.current?.focus();
    } catch (cause) {
      setError({ code: "ipc_failed", message: String(cause), retryable: true });
    } finally {
      setSending(false);
    }
  }

  async function attachFiles(paths: string[]) {
    if (!paths.length || busy) return;
    setImporting(true);
    setError(null);
    try {
      const chatId = await ensureChat();
      if (!chatId) return;
      for (const path of paths) await attachTo(chatId, path);
    } catch (cause) {
      setError({ code: "ipc_failed", message: String(cause), retryable: true });
    } finally {
      setImporting(false);
    }
  }

  async function removeFile(id: string) {
    const r = await window.raven.removeFile(id);
    if (r.ok) setFiles((f) => f.filter((x) => x.id !== id));
    else setError(r.error);
  }

  async function importAfterEffects() {
    if (importing || running) return;
    setImporting(true);
    const chatId = await ensureChat();
    if (!chatId) return setImporting(false);
    setError(null);
    try {
      const result = await window.raven.importAfterEffects(chatId);
      if (activeRef.current !== chatId) return;
      if (!result.ok) {
        setError(result.error);
      } else if (result.data) {
        setImportedId(result.data.id);
        setDocsKey((key) => key + 1);
      }
    } catch (cause) {
      if (activeRef.current === chatId) setError({ code: "ipc_failed", message: String(cause), retryable: true });
    } finally {
      setImporting(false);
    }
  }

  async function attachFootage() {
    if (importing || running) return;
    setImporting(true);
    const chatId = await ensureChat();
    if (!chatId) return setImporting(false);
    setError(null);
    try {
      const result = await window.raven.attachFootage(chatId);
      if (activeRef.current !== chatId) return;
      if (!result.ok) setError(result.error);
      else if (result.data) setFootageCount(result.data.count);
    } catch (cause) {
      if (activeRef.current === chatId) setError({ code: "ipc_failed", message: String(cause), retryable: true });
    } finally {
      setImporting(false);
    }
  }


  // Voice: the service listens and transcribes locally; speech starts, corrects ("no, the other one") or stops tasks.
  async function toggleVoice() {
    if (voicePending || (!voice?.listening && (changing || sending))) return;
    const action = voice?.listening ? "stop" : "start";
    voiceVersion.current++;
    setVoicePending(action);
    setError(null);
    try {
      const id = action === "start" ? await ensureChat() : activeId;
      if (action === "start" && !id) return;
      const r = await window.raven.voice(action, id ?? undefined, mode);
      if (r.ok) {
        setVoice(r.data);
        setNeedsSpeech(false);
      } else {
        setVoice(null);
        if (r.error.code === "voice_model_missing") setNeedsSpeech(true);
        else setError(r.error);
      }
    } catch (cause) {
      setError({ code: "ipc_failed", message: String(cause), retryable: true });
    } finally {
      setVoicePending(null);
    }
  }

  useEffect(() => {
    if (voicePending || !status) return;
    const version = voiceVersion.current;
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      const r = await window.raven.voice("status");
      if (disposed || voiceVersion.current !== version) return;
      if (r.ok) {
        setVoice(r.data);
        if (r.data.listening && r.data.chat_id && r.data.chat_id !== activeRef.current) {
          await openChat(r.data.chat_id);
        }
      } else if (voice?.listening) {
        setError(r.error);
        setVoice(null);
      }
      if (!disposed) timer = setTimeout(poll, r.ok && r.data.listening ? 200 : 2500);
    }
    void poll();
    return () => { disposed = true; clearTimeout(timer); };
  }, [voicePending, !!status, voice?.listening]);

  useEffect(() => {
    const id = voice?.task_id;
    if (changing || !id || voice.chat_id !== activeId || !activeId || id === seenVoiceTask.current) return;
    seenVoiceTask.current = id;
    if (following.current !== id) {
      void reloadMessages(activeId);
      void follow(activeId, id);
    }
  }, [voice, activeId, changing, follow, reloadMessages]);

  useEffect(() => {
    function shortcut(event: globalThis.KeyboardEvent) {
      if (document.querySelector("dialog[open]")) return;
      if (event.key === "Escape") {
        setMenu(false);
        setNoting(false);
      }
      if (event.ctrlKey && event.key.toLowerCase() === "n" && !event.repeat) {
        event.preventDefault();
        document.querySelector<HTMLButtonElement>("[data-testid=new-chat]")?.click();
      }
      if (event.ctrlKey && event.key.toLowerCase() === "m" && !event.repeat) {
        event.preventDefault();
        document.querySelector<HTMLButtonElement>("[data-testid=voice]")?.click();
      }
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, []);

  useEffect(() => window.raven.onOpen((target) => {
    if (target.view === "agents") setView("agents");
    else if (target.chatId && target.chatId !== activeRef.current) void openChat(target.chatId);
    else setView("now");
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }), []);

  async function control(action: "pause" | "cancel" | "resume") {
    if (!task || !activeId || controlling) return;
    setControlling(true);
    try {
      const r = await window.raven.controlTask(task.id, action);
      setError(r.ok || r.error.code === "task_not_running" ? null : r.error);
      if (r.ok && action === "resume") {
        setTask({ ...task, status: "running", reason: "resumed", steps: [] });
      }
      void follow(activeId, task.id, task.lastSeq);
    } catch (cause) {
      setError({ code: "ipc_failed", message: String(cause), retryable: true });
    } finally {
      setControlling(false);
    }
  }

  async function decide(decision: "approve" | "deny") {
    if (!task || !activeId || deciding) return;
    setDeciding(true);
    try {
      const r = await window.raven.approveTask(task.id, decision);
      // 409 not_waiting_for_approval: the task already moved on; resync quietly. Other errors stay visible.
      setError(r.ok || r.error.code === "not_waiting_for_approval" ? null : r.error);
      if (r.ok) setTask({ ...task, status: "running", reason: decision === "approve" ? "approved" : "denied", steps: [], result: null });
      void follow(activeId, task.id, task.lastSeq);
    } catch (e) {
      setError({ code: "ipc_failed", message: String(e), retryable: true });
      void follow(activeId, task.id, task.lastSeq);
    } finally {
      setDeciding(false);
    }
  }

  async function skip() {
    if (!task || !activeId || deciding) return;
    setDeciding(true);
    try {
      const r = await window.raven.skipStep(task.id);
      setError(r.ok || r.error.code === "nothing_to_skip" ? null : r.error);
      if (r.ok) setTask({ ...task, status: "running", reason: "skipped", result: null });
      void follow(activeId, task.id, task.lastSeq);
    } catch (e) {
      setError({ code: "ipc_failed", message: String(e), retryable: true });
    } finally {
      setDeciding(false);
    }
  }

  function onComposerKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void send();
    }
  }

  const serviceDown = statusError !== null;
  const busy = controlling || sending || changing || importing || !!voicePending;
  // Other tasks go on while you look elsewhere; only an open microphone ties the window to its chat.
  const locked = busy || deciding || !!voice?.listening;
  const paused = task?.status === "paused";
  const canStart = !!status?.ready && !serviceDown;
  const voiceError = voicePending ? null : voice?.error;
  const empty = !activeId || (!task && messages.length === 0);
  const work = overview?.tasks.find((t) => t.id === task?.id);
  const steps = readSteps(task?.steps ?? []);
  const lastUser = messages.findLastIndex((m) => m.role === "user");
  const next = overview?.tasks.find((t) => t.state === "waiting" && t.position === 1 && t.id !== task?.id);
  const chat = chats.find((c) => c.id === activeId);
  const agents = overview?.agents ?? [];
  const agentGone = agentId !== null && !agents.some((a) => a.id === agentId);
  const agentLabel = agents.find((a) => a.id === agentId)?.name ?? (agentId ? chat?.agent_name ?? "Deleted agent" : "Any agent");
  const pictured = task && task.mode === "desktop" ? task.id : finished?.desktop ? finished.id : null;
  const pending = task?.status === "waiting_for_user";
  const question = pending && task.result ? ask({ waiting } as Parameters<typeof ask>[0]) : null;
  const listening = !!voice?.listening || !!voicePending;
  const heard = voicePending === "start" ? "Opening the microphone" : voicePending === "stop" ? "Closing the microphone"
    : voice?.loading ? "Listening, still getting ready" : voice?.partial || "Listening";

  function drop(e: DragEvent) {
    e.preventDefault();
    setDropping(false);
    if (!e.dataTransfer.files.length) return; // a card or some text, not a file
    setView("now");
    void attachFiles([...e.dataTransfer.files].slice(0, 5).map(window.raven.pathOf));
  }

  const talk = <button type="button" data-testid="voice" className={listening ? "talk on" : "talk primary"} onClick={() => void toggleVoice()}
    disabled={!!voicePending || (!voice?.listening && (busy || !canStart || pending))}
    aria-pressed={!!voice?.listening} title="Ctrl+M. Your voice stays on this PC.">
    {voice?.listening ? <span className="active-bars" aria-hidden="true"><i /><i /><i /><i /></span> : <Icon name="mic" size={16} />}
    {voice?.listening ? "Mute" : "Talk"}</button>;

  const composer = (
    <form className={`bar composer${voice?.listening ? " listening" : ""}`} onSubmit={send}>
      <RavenMark />
      <div className="bar-main">
        {shownFiles.length > 0 && <div className="files">{shownFiles.map((f) => <span key={f.id} className="chip" title={f.name}>{shorten(f.name, 26)}
          <button type="button" aria-label={`Remove ${f.name}`} onClick={() => void removeFile(f.id)}><Icon name="close" size={12} /></button></span>)}</div>}
        <label htmlFor="composer" className="sr-only">Tell Raven what to do</label>
        <textarea id="composer" data-testid="composer" ref={composerRef} value={draft} onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onComposerKey} placeholder={listening ? heard : running ? "What should change?" : paused ? "Add something, then continue"
            : empty ? "Tell Raven what to do" : "Change something or ask for more"}
          disabled={changing || sending} autoFocus maxLength={8000} rows={1} />
      </div>
      {!running && !paused && <label className="agent-pick" title={`Agent: ${agentLabel}`}><span className="sr-only">Agent</span>
        <select value={agentId ?? ""} disabled={locked} data-testid="agent" onChange={(e) => setAgentId(e.target.value || null)}>
          <option value="">Any agent</option>
          {agentGone && <option value={agentId}>{agentLabel}</option>}
          {agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </select><Icon name="down" size={13} /></label>}
      {!running && <div className="attach-menu">
        <button type="button" className="round" aria-label="Attach" aria-expanded={menu} title="Attach" disabled={busy || !canStart}
          onClick={() => setMenu(!menu)} data-testid="attach"><Icon name="attach" size={16} /></button>
        {menu && <><button type="button" className="menu-away" aria-label="Close menu" onClick={() => setMenu(false)} />
          <div className="menu" role="menu">
            <button type="button" role="menuitem" onClick={() => { setMenu(false); void window.raven.chooseFile().then((f) => { if (f.ok && f.data) void attachFiles([f.data]); }); }}>Word, PDF or Excel file</button>
            <button type="button" role="menuitem" data-testid="attach-footage" onClick={() => { setMenu(false); void attachFootage(); }}>Footage folder{footageCount ? ` (${footageCount} clips)` : ""}</button>
            <button type="button" role="menuitem" data-testid="import-aep" onClick={() => { setMenu(false); void importAfterEffects(); }}>After Effects project</button>
          </div></>}
      </div>}
      {draft.trim() ? <button data-testid="send" type="submit" className="primary" disabled={busy || !canStart || pending}>
        <Icon name="send" size={15} />{sending ? "Sending" : running ? "Tell Raven" : paused ? "Continue" : "Send"}</button>
        : noting ? <button type="button" onClick={() => setNoting(false)}>Cancel</button> : talk}
    </form>
  );

  const queued = work?.state === "waiting";
  const bar = running && !noting ? (
    <div className="bar status" role="status" data-testid="working">
      <RavenMark />
      <div className="bar-main"><strong>{queued ? "Waiting for the PC" : work?.label ?? "Working"}</strong>
        <span>{listening ? heard : queued ? (work.position === 1 ? "Next in line" : `Number ${work.position} in line`)
          : task.mode === "desktop" ? "Press Esc twice to take control. That stops the task." : "You can keep using your PC."}</span></div>
      {listening ? talk : <button type="button" className="text" onClick={() => { setNoting(true); requestAnimationFrame(() => composerRef.current?.focus()); }}>Change it</button>}
      {!queued && <button type="button" disabled={controlling} onClick={() => void control("pause")} data-testid="pause"><Icon name="pause" size={14} />Pause</button>}
      <button type="button" className="danger" disabled={controlling} onClick={() => void control("cancel")} data-testid="stop"><Icon name="stop" size={14} />{queued ? "Remove" : "Stop"}</button>
    </div>
  ) : pending ? (
    <div className="bar status" role="status" data-testid="task-banner">
      <RavenMark />
      <div className="bar-main">{question ? <><strong data-testid="wait-summary">{question.title}</strong><span>{question.hint}</span></>
        : <strong data-testid="wait-loading">One moment</strong>}</div>
      <button type="button" className="text danger" disabled={controlling} onClick={() => void control("cancel")} data-testid="stop-waiting">Stop</button>
      {question?.skip && <button type="button" disabled={deciding} data-testid={question.approval ? "deny" : "skip"}
        onClick={() => void (question.approval ? decide("deny") : skip())}>Skip this</button>}
      {question?.yes && <button type="button" className="primary" disabled={deciding || controlling} data-testid={question.approval ? "approve" : "resume"}
        onClick={() => void (question.approval ? decide("approve") : control("resume"))}>{question.yes}</button>}
    </div>
  ) : paused && !noting ? (
    <div className="bar status" role="status" data-testid="task-banner">
      <RavenMark />
      <div className="bar-main"><strong>Paused</strong><span>{task.reason ? `${task.reason.charAt(0).toUpperCase()}${task.reason.slice(1)}.` : "Raven kept its place."}</span></div>
      <button type="button" className="text" onClick={() => { setNoting(true); requestAnimationFrame(() => composerRef.current?.focus()); }}>Change it</button>
      <button type="button" className="danger" disabled={controlling} onClick={() => void control("cancel")} data-testid="stop-waiting">Stop</button>
      <button type="button" className="primary" disabled={controlling} onClick={() => void control("resume")} data-testid="resume"><Icon name="play" size={13} />Resume</button>
    </div>
  ) : composer;

  const notices = <>
    {(serviceDown || status?.problem) && <div className="notice bad" role="alert"><span>{statusError?.message ?? status?.problem}</span>
      <button type="button" className="text" onClick={() => void refreshStatus()}>Try again</button></div>}
    {(error || voiceError) && <div className="notice bad" role="alert" data-testid="error"><span>{error?.message ?? voiceError}</span>
      {error && <button type="button" className="text" onClick={() => setError(null)}>Dismiss</button>}</div>}
    {needsSpeech && !listening && <SpeechModel asked onClose={() => setNeedsSpeech(false)} />}
    {importing && <div className="notice" role="status">Reading what you attached</div>}
    {status?.simulated && <div className="notice" role="status">Offline fixture. Replies are simulated, not from a live model.</div>}
  </>;

  return (
    <div className="app" data-ready={canStart} onDragEnter={(e) => { e.preventDefault(); if (e.dataTransfer.types.includes("Files")) setDropping(true); }}
      onDragOver={(e) => e.preventDefault()} onDrop={drop}>
      <header className="titlebar">
        <span className="brand"><RavenMark /><span>Raven</span></span>
        <nav className="tabs" aria-label="Main">
          {([["now", "Now"], ["agents", "Agents"], ["history", "History"]] as const).map(([id, name]) =>
            <button key={id} type="button" aria-current={view === id ? "page" : undefined} data-testid={`tab-${id}`} onClick={() => setView(id)}>
              {name}{id === "agents" && overview?.tasks.some((t) => t.state === "needs_you") && <i title="Someone needs you" />}</button>)}
        </nav>
        <span className="tools">
          <button type="button" className="icon-button quick-new" data-testid="new-chat" aria-label="New task" title="New task (Ctrl+N)"
            onClick={newChat} disabled={locked}><Icon name="plus" /></button>
          {status && <AgentSettings status={status} refresh={() => void refreshStatus()} />}
        </span>
      </header>

      <main className={`view-${view}`}>
        {view === "agents" ? <Agents overview={overview} status={status} refresh={refreshOverview} onOpen={(id) => void openChat(id)}
          locked={locked} onGive={(id) => { newChat(); setAgentId(id); }} />
          : view === "history" ? <History chats={chats} onOpen={(id) => void openChat(id)} disabled={locked} />
          : empty ? <div className="ready">
            <h1>What should Raven do?</h1>
            {composer}
            {notices}
            {chats.some(used) && <section className="again"><h2>Pick up again</h2>
              <ChatRows chats={chats.filter(used).slice(0, 4)} onOpen={(id) => void openChat(id)} disabled={locked} /></section>}
          </div>
          : <>
            <div className={hasFrame || hasDocs ? "session staged" : "session"}>
              <div className="stage">
                {pictured && <LiveView key={pictured} taskId={pictured} live={!!running} waiting={pending} onFrame={setHasFrame} />}
                {activeId && <DocsSlot key={activeId} chatId={activeId} refreshKey={docsKey} focusId={importedId ?? docChanges?.items[0]?.id ?? null} onHasDocs={setHasDocs} />}
              </div>
              <section className="log" aria-label="Session activity" aria-live="polite">
                {messages.map((m, i) => (
                  <article key={m.id} className={`msg ${m.role}${i === lastUser ? " goal" : ""}${entering(m) ? " enter" : ""}`} data-role={m.role}>
                    {i === lastUser && <div className="agent-name">{chat?.agent_name ?? "Any agent"}</div>}
                    <div className="msg-text">{m.role === "assistant" ? <Reply text={m.text} /> : m.text}</div>
                    {m.role === "assistant" && <div className="msg-meta">
                      <span title={`${m.provider ?? "?"} · ${m.model ?? "?"}`}>{m.model ?? m.provider ?? "?"}</span>
                      {m.simulated && <span className="badge">Simulated, not a live model</span>}
                      {browserSteps?.messageId === m.id && <span>Used Chrome</span>}
                      {docChanges?.messageId === m.id && docChanges.items.map((d) => <span key={d.id}>{d.title} v{d.version}</span>)}
                      <CopyButton text={m.text} />
                    </div>}
                  </article>
                ))}
                {task && task.status !== "cancelled" && <ol className="steps" aria-label="Steps">
                  {steps.slice(-9).map((step, i) => <li key={`${steps.length > 9 ? steps.length - 9 + i : i}`} className={step.ok ? "ok" : "miss"}>
                    <Icon name={step.ok ? "check" : "close"} size={15} />{step.text}{step.count > 1 && ` (${step.count} times)`}</li>)}
                  <li className="current"><i />{pending ? "Waiting for you" : paused ? "Paused" : queued ? "Waiting for the PC" : work?.label ?? "Working"}</li>
                </ol>}
                {pending && approvalTarget && <div data-testid="wait-target">{approvalTarget}</div>}
                {pending && approvalFields.length > 0 && <ul className="wait-fields" data-testid="wait-fields">
                  {approvalFields.map((f, i) => <li key={i}>{f.label}: {f.value}</li>)}</ul>}
                {pending && <p className="muted">Deleting, sending, paying and passwords are always yours. Raven marks the place and waits.</p>}
                {running && next && <div className="next"><strong>Next on this PC</strong>
                  <span>{next.agent_name ?? `"${shorten(next.goal, 60)}"`} will start when this is done.</span></div>}
                {finished && finished.steps > 0 && <p className="muted">{finished.steps} step{finished.steps === 1 ? "" : "s"}
                  {finished.seconds !== null && ` in ${finished.seconds < 90 ? `${finished.seconds} seconds` : `${Math.round(finished.seconds / 60)} minutes`}`}</p>}
                {task?.status === "cancelled" && <div className="notice" role="status" data-testid="task-banner"><span><strong>Stopped.</strong>{" "}
                  {task.result?.completed_effects?.length ? `Already done: ${task.result.completed_effects.join("; ")}. ` : ""}
                  {task.result?.uncertain_effects?.length ? `Not sure whether it happened: ${task.result.uncertain_effects.join("; ")}. ` : ""}
                  {task.result?.note ?? ""}</span></div>}
                <div ref={threadEnd} />
              </section>
            </div>
            <div className="dock">{notices}{bar}</div>
          </>}
      </main>
      {dropping && <div className="drop-here" onDragLeave={() => setDropping(false)}><div><strong>Drop it here for Raven</strong><span>Word, PDF or Excel</span></div></div>}
    </div>
  );
}

/** Shows the documents panel only when the chat has documents, and tells the layout whether to make room. */
function DocsSlot(props: { chatId: string; refreshKey: number; focusId: string | null; onHasDocs: (v: boolean) => void }) {
  const { chatId, refreshKey, onHasDocs } = props;
  useEffect(() => {
    let current = true;
    void window.raven.listDocuments(chatId).then((r) => {
      if (current) onHasDocs(r.ok && r.data.length > 0);
    });
    return () => { current = false; };
  }, [chatId, refreshKey, onHasDocs]);
  return <DocumentsPanel chatId={chatId} refreshKey={refreshKey} focusId={props.focusId} />;
}
