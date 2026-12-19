import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import type { ChatMessage, ChatSummary, ErrorBody } from "../../../../packages/contracts/src/index";
import type { ServiceStatus, TaskInfo, VoiceStatus } from "./global";
import { DocumentsPanel } from "./Documents";
import { ModelKey } from "./ModelKey";

/** The task the open chat is following: running (live steps), paused / waiting (resumable) or just stopped. */
interface Tracked {
  id: string;
  status: TaskInfo["status"];
  reason: string | null;
  steps: string[];
  lastSeq: number;
  result: TaskInfo["result"];
}

const POLL_MS = 600;
/** How often the app looks for chats and tasks it did not start itself (voice, the notch, the API). */
const WATCH_MS = 3000;

export function App() {
  const [status, setStatus] = useState<ServiceStatus | null>(null);
  const [statusError, setStatusError] = useState<ErrorBody | null>(null);
  const [chats, setChats] = useState<ChatSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [requestMode, setRequestMode] = useState<"act" | "desktop" | null>(null);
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
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const threadEnd = useRef<HTMLDivElement>(null);
  const followToken = useRef(0); // bumping it stops the current follow loop (chat switched, task ended)
  const activeRef = useRef<string | null>(null);
  activeRef.current = activeId;
  const taskRef = useRef<Tracked | null>(null);
  taskRef.current = task;
  const following = useRef<string | null>(null); // the task id a follow loop is polling right now
  const statusRef = useRef<ServiceStatus | null>(null);
  statusRef.current = status;
  const openedAt = useRef(Date.now()); // replies newer than this animate in; history loads still

  const mode = requestMode ?? (status?.desktop_control ? "desktop" : "act");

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

  const refreshChats = useCallback(async () => {
    const r = await window.raven.listChats();
    if (r.ok) setChats(r.data);
  }, []);

  useEffect(() => {
    void refreshStatus();
    void refreshChats();
  }, [refreshStatus, refreshChats]);

  useEffect(() => {
    threadEnd.current?.scrollIntoView({ block: "end" });
  }, [messages, task?.steps.length, task?.status]);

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
      if (ev.ok && ev.data.events.length) {
        lastSeq = ev.data.last_seq;
        const lines = ev.data.events.filter((e) => e.kind === "step" && e.reason).map((e) => e.reason as string);
        if (lines.length) setTask((t) => (t && t.id === taskId ? { ...t, steps: [...t.steps, ...lines].slice(-8), lastSeq } : t));
      }
      const t = await window.raven.getTask(taskId);
      if (followToken.current !== token) return;
      if (!t.ok) { setError(t.error); return; }
      const info = t.data;
      setTask((cur) => ({ id: taskId, status: info.status, reason: info.status_reason, steps: cur?.id === taskId ? cur.steps : [],
        lastSeq, result: info.result }));
      if (info.status !== "running" && info.status !== "queued") {
        await reloadMessages(chatId);
        const res = info.result;
        if (info.status === "completed") {
          if (res?.message_id && res.browser_steps) setBrowserSteps({ messageId: res.message_id, steps: res.browser_steps });
          if (res?.message_id && res.artifacts?.length) setDocChanges({ messageId: res.message_id, items: res.artifacts });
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
        if (!statusRef.current) await refreshStatus(); // the service may still be starting (installed app)
        await refreshChats();
        const chatId = activeRef.current;
        if (!chatId || following.current) return;
        const tasks = await window.raven.chatTasks(chatId);
        if (!tasks.ok || activeRef.current !== chatId || following.current) return;
        const t = tasks.data[0];
        const cur = taskRef.current;
        if (t && (t.status === "running" || t.status === "waiting_for_user" || t.status === "paused")) {
          if (cur?.id === t.task_id && cur.status === t.status) return;
          setTask({ id: t.task_id, status: t.status, reason: t.reason, steps: cur?.id === t.task_id ? cur.steps : [],
            lastSeq: cur?.id === t.task_id ? cur.lastSeq : 0, result: cur?.id === t.task_id ? cur.result : null });
          if (t.status !== "paused") void follow(chatId, t.task_id, cur?.id === t.task_id ? cur.lastSeq : 0);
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

  async function openChat(id: string) {
    followToken.current++;
    setError(null);
    setTask(null);
    const r = await window.raven.getChat(id);
    if (!r.ok) return setError(r.error);
    openedAt.current = Date.now();
    setActiveId(id);
    setMessages(r.data.messages);
    setDocChanges(null);
    setImportedId(null);
    composerRef.current?.focus();
    // A task may be running, paused or waiting in this chat (also after a restart): pick it up.
    const tasks = await window.raven.chatTasks(id);
    const t = tasks.ok ? tasks.data[0] : undefined;
    if (t) {
      setTask({ id: t.task_id, status: t.status, reason: t.reason, steps: [], lastSeq: 0, result: null });
      // A waiting task needs its wait details (kind, summary), which only GET /tasks/{id} carries.
      if (t.status === "running" || t.status === "waiting_for_user") void follow(id, t.task_id);
    }
  }

  async function newChat() {
    followToken.current++;
    setError(null);
    setTask(null);
    const r = await window.raven.createChat();
    if (!r.ok) return setError(r.error);
    setChats((c) => [r.data, ...c]);
    openedAt.current = Date.now();
    setActiveId(r.data.id);
    setMessages([]);
    setImportedId(null);
    requestAnimationFrame(() => composerRef.current?.focus());
  }

  const running = task?.status === "running";
  const driving = running && mode === "desktop";
  /** Only what arrives while you watch animates: your message as you send it and Raven's reply. */
  const entering = (m: ChatMessage) =>
    m.id.startsWith("pending-") || (m.role === "assistant" && Date.parse(m.created_at) > openedAt.current);
  // Wait details count only while the task is actually waiting: result.waiting can linger once it runs again.
  const waiting = task?.status === "waiting_for_user" ? task.result?.waiting ?? null : null;
  // openChat restores a waiting task without its details (result null) until the first getTask returns.
  const waitLoading = task?.status === "waiting_for_user" && task.result === null;
  // Wait text comes from model / page data: render strings only.
  const str = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v : null);
  const waitText = waiting ? str(waiting.detail?.summary) ?? str(waiting.reason) : null;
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
    if (!activeId || !text || running || importing) return;
    setError(null);
    const optimistic: ChatMessage = {
      id: `pending-${Date.now()}`, role: "user", text, provider: null, model: null, simulated: false,
      created_at: new Date().toISOString(),
    };
    setMessages((m) => [...m, optimistic]);
    setDraft("");
    setImportedId(null);
    const r = await window.raven.sendMessage(activeId, text, mode);
    if (!r.ok) {
      setError(r.error);
      await reloadMessages(activeId);
      return;
    }
    setTask({ id: r.data.task_id, status: "running", reason: null, steps: [], lastSeq: 0, result: null });
    void follow(activeId, r.data.task_id);
    composerRef.current?.focus();
  }

  async function importAfterEffects() {
    const chatId = activeId;
    if (!chatId || importing || running) return;
    setImporting(true);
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
    const chatId = activeId;
    if (!chatId || importing || running) return;
    setImporting(true);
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
    if (!activeId) return;
    const r = voice?.listening ? await window.raven.voice("stop") : await window.raven.voice("start", activeId, mode);
    if (!r.ok) return setError(r.error);
    setError(null);
    setVoice(r.data);
  }

  useEffect(() => {
    if (!voice?.listening) return;
    const timer = setInterval(() => {
      void window.raven.voice("status").then((r) => { if (r.ok) setVoice(r.data); });
    }, 400);
    return () => clearInterval(timer);
  }, [voice?.listening]);

  async function control(action: "pause" | "cancel" | "resume") {
    if (!task || !activeId) return;
    const r = await window.raven.controlTask(task.id, action);
    if (!r.ok) return setError(r.error);
    setError(null);
    if (action === "resume") {
      setTask({ ...task, status: "running", reason: "resumed", steps: [] });
      void follow(activeId, task.id, task.lastSeq);
    } else if (!running) {
      // Stopping a paused task needs no running code: refresh its state directly.
      void follow(activeId, task.id, task.lastSeq);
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

  function onComposerKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) void send();
  }

  const serviceDown = statusError !== null;

  return (
    <div className={activeId && hasDocs ? "app with-docs" : "app"}>
      <aside className="sidebar" aria-label="Chats">
        <div className="brand">Raven</div>
        <button data-testid="new-chat" className="primary" onClick={newChat} disabled={serviceDown}>
          New chat
        </button>
        <ul className="chat-list">
          {chats.map((c) => (
            <li key={c.id}>
              <button
                className={c.id === activeId ? "chat-item active" : "chat-item"}
                data-chat-id={c.id}
                aria-current={c.id === activeId ? "true" : undefined}
                onClick={() => void openChat(c.id)}
              >
                {c.title}
              </button>
            </li>
          ))}
        </ul>
        <ModelKey status={status} onChanged={() => void refreshStatus()} />
      </aside>

      <main className="main">
        <header className="statusbar" aria-live="polite">
          {serviceDown ? (
            <span className="pill bad">Service: {statusError.message}</span>
          ) : status ? (
            <>
              <span className={status.ready ? "pill ok" : "pill bad"}>
                {status.ready ? "Ready" : "Not ready"}
              </span>
              <span className="pill">Provider: {status.provider}</span>
              <span className="pill">Model: {status.model ?? "not configured"}</span>
              {status.simulated && <span className="pill warn">Offline fixture — replies are simulated</span>}
              {status.problem && <span className="pill bad">{status.problem}</span>}
              <span className={status.browser?.connected ? "pill ok" : "pill"} data-testid="browser-pill">
                {status.browser?.connected ? "Browser: connected" : "Browser: not connected"}
              </span>
            </>
          ) : (
            <span className="pill">Connecting…</span>
          )}
          {status?.desktop_control && (
            <select className="mode-picker" aria-label="Raven task mode" value={mode} disabled={running}
              onChange={(event) => setRequestMode(event.currentTarget.value === "desktop" ? "desktop" : "act")}>
              <option value="desktop">PC control</option>
              <option value="act">Browser and files</option>
            </select>
          )}
          {mode === "act" && <button className="ghost" onClick={() => void importAfterEffects()} disabled={!activeId || running || importing || serviceDown}
            data-testid="import-aep">
            {importing ? "Importing AEP…" : "Import AEP"}
          </button>}
          {mode === "desktop" && <button className="ghost" onClick={() => void attachFootage()} disabled={!activeId || running || importing || serviceDown}
            data-testid="attach-footage">{importing ? "Scanning footage…" : footageCount ? `Footage · ${footageCount} clips` : "Attach footage"}</button>}
          <button className="ghost" onClick={() => void refreshStatus()} aria-label="Refresh service status">
            Refresh
          </button>
        </header>

        <section className="thread" aria-label="Conversation" aria-live="polite">
          {!activeId && (
            <div className="empty">
              <h2>Tell Raven what to do on your PC.</h2>
              <p>Raven watches the app window it is using, so it can work in editors and canvases, not only in menus. Start a chat to begin.</p>
            </div>
          )}
          {activeId && messages.length === 0 && !running && (
            <div className="empty">
              <h2>What should Raven do?</h2>
              <div className="try">
                {["Open Notepad and write a shopping list", "In Calculator, work out 12 times 7", "Show me how to change the font in Word"].map((example, i) => (
                  <button key={example} type="button" onClick={() => { setDraft(example); composerRef.current?.focus(); }}><span>{i + 1}</span>{example}</button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m) => (
            <article key={m.id} className={`msg ${m.role}${entering(m) ? " enter" : ""}`} data-role={m.role}>
              <div className="msg-text">{m.text}</div>
              <div className="msg-meta">
                {m.role === "assistant" ? `${m.provider ?? "?"} · ${m.model ?? "?"}` : "You"}
                {m.simulated && <span className="badge">Simulated — not a live model</span>}
                {browserSteps?.messageId === m.id && (
                  <span className="badge info">Used the browser: {browserSteps.steps} step{browserSteps.steps === 1 ? "" : "s"}</span>
                )}
                {docChanges?.messageId === m.id && docChanges.items.map((d) => (
                  <span key={d.id} className="badge info">{d.title} v{d.version}</span>
                ))}
              </div>
            </article>
          ))}
          {running && (
            <div className={driving ? "msg assistant pending enter driving" : "msg assistant pending enter"} role="status"
              data-testid="working">
              <div className="working-head">
                <span className="pulse-dot" aria-hidden="true" />
                <span className="run-title">{driving ? "Raven is driving your PC" : "Working…"}</span>
              </div>
              {driving && <div className="driving-hint">Raven sees the app window it is using. Move the mouse or press a key to take over · Esc Esc stops</div>}
              {task.steps.length > 0 && (
                <ol className="steps">{task.steps.map((s, i) => <li key={stepKey(task.steps, i)}>{s}</li>)}</ol>
              )}
              <div className="task-actions">
                <button onClick={() => void control("pause")} data-testid="pause">Pause</button>
                <button onClick={() => void control("cancel")} data-testid="stop">Stop</button>
              </div>
            </div>
          )}
          <div ref={threadEnd} />
        </section>

        {task && (task.status === "paused" || task.status === "waiting_for_user") && (
          <div className={task.status === "waiting_for_user" ? "task-banner warn" : "task-banner"} role="status" data-testid="task-banner">
            <div>
              {waitLoading ? (
                <strong data-testid="wait-loading">Loading…</strong>
              ) : waiting ? (
                waiting.kind === "approval" ? (
                  <>
                    <strong data-testid="wait-summary">{waitText ?? "Approval needed"}</strong>
                    {approvalTarget && <div data-testid="wait-target">{approvalTarget}</div>}
                    {approvalFields.length > 0 && (
                      <ul className="wait-fields" data-testid="wait-fields">
                        {approvalFields.map((f, i) => <li key={i}>{f.label}: {f.value}</li>)}
                      </ul>
                    )}
                    <div>Raven is asking before it goes ahead.</div>
                  </>
                ) : waiting.kind === "payment" ? (
                  <>
                    <strong data-testid="wait-summary">Reached payment page — over to you</strong>
                    {str(waiting.detail?.summary) && <div data-testid="wait-approved">{str(waiting.detail?.summary)}</div>}
                  </>
                ) : (
                  <>
                    <strong data-testid="wait-summary">{str(waiting.reason) ?? "Waiting for you"}</strong>
                    <div>Finish it in Chrome, then press Resume</div>
                  </>
                )
              ) : (
                <>
                  <strong>{task.status === "paused" ? "Task paused" : "Waiting for you"}</strong>
                  {task.reason ? `: ${task.reason}` : ""}
                </>
              )}
            </div>
            <div className="task-actions">
              {waitLoading ? null : waiting?.kind === "approval" ? (
                <>
                  <button className="primary" onClick={() => void decide("approve")} data-testid="approve" disabled={deciding}>Approve</button>
                  <button onClick={() => void decide("deny")} data-testid="deny" disabled={deciding}>Deny</button>
                </>
              ) : waiting?.kind === "payment" ? null : (
                <button className="primary" onClick={() => void control("resume")} data-testid="resume">Resume</button>
              )}
              <button onClick={() => void control("cancel")} data-testid="stop-waiting">Stop</button>
            </div>
          </div>
        )}
        {task && task.status === "cancelled" && (
          <div className="task-banner" role="status" data-testid="task-banner">
            <div>
              <strong>Task stopped.</strong>{" "}
              {task.result?.completed_effects?.length ? `Already done: ${task.result.completed_effects.join("; ")}. ` : "Nothing had been changed yet. "}
              {task.result?.uncertain_effects?.length ? `Unsure whether it happened: ${task.result.uncertain_effects.join("; ")}. ` : ""}
              {task.result?.note ?? ""}
            </div>
            <div className="task-actions"><button onClick={() => setTask(null)}>Dismiss</button></div>
          </div>
        )}

        {error && (
          <div className="error" role="alert" data-testid="error">
            <strong>{error.code}</strong>: {error.message}
            {error.retryable ? " (you can retry)" : ""}
          </div>
        )}

        {voice?.listening && (
          <div className="voice-line" role="status" data-testid="voice-line">
            {voice.partial ? `Hearing: ${voice.partial}` : "Listening… start speaking, or say stop to stop a task."}
          </div>
        )}

        <form className="composer" onSubmit={send}>
          <label htmlFor="composer" className="sr-only">
            Message Raven
          </label>
          <textarea
            id="composer"
            data-testid="composer"
            ref={composerRef}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onComposerKey}
            placeholder={activeId ? "Type a request… (Ctrl+Enter to send)" : "Open a chat first"}
            disabled={!activeId}
            maxLength={8000}
            rows={3}
          />
          <button
            type="button"
            data-testid="voice"
            onClick={() => void toggleVoice()}
            disabled={!activeId}
            aria-pressed={!!voice?.listening}
            title="Talk to Raven. Audio stays on this PC; say stop to stop a task."
          >
            {voice?.listening ? "Stop listening" : "Listen"}
          </button>
          <button
            data-testid="send"
            type="submit"
            className="primary"
            disabled={!activeId || !draft.trim() || running || importing}
          >
            Send
          </button>
        </form>
      </main>
      {activeId && (
        <DocsSlot chatId={activeId} refreshKey={docsKey} focusId={importedId ?? docChanges?.items[0]?.id ?? null} onHasDocs={setHasDocs} />
      )}
    </div>
  );
}

/** A step's key stays the same as older steps scroll off the top (text plus which repeat of it), so only new steps
 *  mount, and only they animate in. */
function stepKey(steps: string[], i: number): string {
  const s = steps[i];
  return `${steps.slice(0, i).filter((x) => x === s).length}:${s}`;
}

/** Shows the documents panel only when the chat has documents, and tells the layout whether to make room. */
function DocsSlot(props: { chatId: string; refreshKey: number; focusId: string | null; onHasDocs: (v: boolean) => void }) {
  const { chatId, refreshKey, onHasDocs } = props;
  useEffect(() => {
    void (async () => {
      const r = await window.raven.listDocuments(chatId);
      onHasDocs(r.ok && r.data.length > 0);
    })();
  }, [chatId, refreshKey, onHasDocs]);
  return <DocumentsPanel chatId={chatId} refreshKey={refreshKey} focusId={props.focusId} />;
}
