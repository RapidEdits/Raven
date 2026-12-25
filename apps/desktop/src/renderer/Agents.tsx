import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Agent, AgentValues, Overview, ServiceStatus, Work, WorkState } from "./global";
import { Icon } from "./Icons";
import { agentName, ask, clock } from "./work";

const GROUPS: [WorkState, string][] = [
  ["needs_you", "Needs you"], ["using_pc", "Using the PC"], ["waiting", "Waiting for the PC"],
  ["background", "In the background"], ["paused", "Paused"],
];
const PLACES = ["", "Next", "Second in line", "Third in line", "Fourth in line", "Fifth in line"];

function uses(a: Agent): string {
  const parts = a.use_pc ? (a.apps.length ? a.apps : ["Any app on this PC"]) : [];
  return [...parts, ...(a.use_chrome ? ["Chrome"] : []), ...(a.read_files ? ["Attached files"] : [])].join(", ") || "Answers only";
}

type Props = { overview: Overview | null; status: ServiceStatus | null; refresh: () => Promise<void>; onOpen: (chatId: string) => void };

export function Agents({ overview, status, refresh, onOpen }: Props) {
  const [editing, setEditing] = useState<Agent | "new" | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const tasks = overview?.tasks ?? [];
  const user = tasks.find((t) => t.state === "using_pc");

  async function run(work: () => Promise<{ ok: boolean; error?: { message: string } }>) {
    setBusy(true);
    try {
      const r = await work();
      setError(r.ok ? "" : r.error?.message ?? "That didn't work.");
      await refresh();
    } catch (cause) {
      setError(String(cause));
    } finally {
      setBusy(false);
    }
  }

  if (editing) return <EditAgent key={editing === "new" ? "new" : editing.id} agent={editing === "new" ? null : editing} status={status}
    onDone={() => { setEditing(null); void refresh(); }} />;

  const row = (t: Work) => {
    const control = (action: "pause" | "cancel" | "resume") => () => void run(() => window.raven.controlTask(t.id, action));
    const time = t.elapsed_s !== null ? `, ${clock(t.elapsed_s)} so far` : "";
    const detail = t.state === "needs_you" ? ask(t).title
      : t.state === "waiting" ? (t.position === 1 && user ? `Next, after ${agentName(user)}` : PLACES[t.position ?? 0] ?? `Number ${t.position} in line`)
      : t.state === "paused" ? t.label ?? "Paused" : `${t.label ?? "Working"}${time}`;
    return <li key={t.id} className="work" data-task-id={t.id}>
      <span className="who">{agentName(t)}</span>
      <span className="what"><span title={t.goal}>{t.goal}</span><span className={`detail ${t.state}`}>{detail}</span></span>
      <span className="actions">
        {t.state === "needs_you" && <>{ask(t).skip && <button type="button" disabled={busy} onClick={() => void run(() => window.raven.skipStep(t.id))}>Skip</button>}
          <button type="button" className="primary" onClick={() => onOpen(t.chat_id)}>Show me</button></>}
        {t.state === "using_pc" && <><button type="button" disabled={busy} onClick={control("pause")}>Pause</button>
          <button type="button" onClick={() => onOpen(t.chat_id)}>Watch</button></>}
        {t.state === "waiting" && <><button type="button" disabled={busy} onClick={control("cancel")}>Remove</button>
          <button type="button" disabled={busy || t.position === 1} onClick={() => void run(() => window.raven.runFirst(t.id))}>Run first</button></>}
        {t.state === "background" && <><button type="button" className="danger" disabled={busy} onClick={control("cancel")}>Stop</button>
          <button type="button" onClick={() => onOpen(t.chat_id)}>Open</button></>}
        {t.state === "paused" && <><button type="button" className="danger" disabled={busy} onClick={control("cancel")}>Stop</button>
          <button type="button" disabled={busy} onClick={control("resume")}>Resume</button></>}
      </span>
    </li>;
  };

  return <div className="page agents-page">
    <div className="agents-work">
      <h1>Agents</h1>
      <p className="muted">One agent uses the PC at a time. The rest wait their turn or work in the background.</p>
      {error && <p className="notice bad" role="alert">{error}</p>}
      {GROUPS.map(([state, title]) => {
        const group = tasks.filter((t) => t.state === state);
        return group.length > 0 && <section key={state}><h2>{title}</h2><ul className="rows">{group.map(row)}</ul></section>;
      })}
      {overview && tasks.length === 0 && <p className="quiet">Nothing is running. Give an agent a task from Now or from the notch.</p>}
    </div>
    <aside className="roster" aria-label="Your agents">
      <div className="roster-head"><h2>Your agents</h2><button type="button" className="primary" onClick={() => setEditing("new")} data-testid="new-agent">New agent</button></div>
      <ul>
        {overview?.agents.map((a) => <li key={a.id}><span><strong>{a.name}</strong><span title={uses(a)}>{uses(a)}</span></span>
          <button type="button" className="text" aria-label={`Edit ${a.name}`} onClick={() => setEditing(a)}>Edit</button></li>)}
        <li><span><strong>Any agent</strong><span>Everything you allow in Settings</span></span><span className="muted">Built in</span></li>
      </ul>
    </aside>
  </div>;
}

const BLANK: AgentValues = { name: "", instructions: "", apps: [], speed: "balanced", use_pc: true, use_chrome: false, read_files: true, background: false };

function EditAgent({ agent, status, onDone }: { agent: Agent | null; status: ServiceStatus | null; onDone: () => void }) {
  const [v, setV] = useState<AgentValues>(() => {
    if (!agent) return BLANK;
    const { name, instructions, apps, speed, use_pc, use_chrome, read_files, background } = agent;
    return { name, instructions, apps, speed, use_pc, use_chrome, read_files, background };
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState(false);
  const [app, setApp] = useState("");
  const [installed, setInstalled] = useState<string[] | null>(null);
  const remove = useRef<HTMLDialogElement>(null);
  const set = (part: Partial<AgentValues>) => setV((old) => ({ ...old, ...part }));

  useEffect(() => {
    if (adding && !installed) void window.raven.listApps().then((r) => setInstalled(r.ok ? r.data : []));
  }, [adding, installed]);

  function addApp(name: string) {
    const clean = name.trim();
    if (clean && !v.apps.some((a) => a.toLowerCase() === clean.toLowerCase())) set({ apps: [...v.apps, clean] });
    setApp("");
    setAdding(false);
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    const r = await window.raven.saveAgent(agent?.id ?? null, v);
    setBusy(false);
    if (r.ok) onDone();
    else setError(r.error.message);
  }

  async function destroy() {
    if (!agent) return;
    setBusy(true);
    const r = await window.raven.deleteAgent(agent.id);
    setBusy(false);
    remove.current?.close();
    if (r.ok) onDone();
    else setError(r.error.message);
  }

  const wanted = app.trim().toLowerCase();
  const matches = (installed ?? []).filter((a) => !v.apps.includes(a) && a.toLowerCase().includes(wanted)).slice(0, 6);
  const toggle = (key: "use_pc" | "use_chrome" | "read_files" | "background", title: string, text: string, disabled = false) =>
    <label className={disabled ? "toggle off" : "toggle"}><span><strong>{title}</strong><span>{text}</span></span>
      <input type="checkbox" role="switch" checked={v[key] && !disabled} disabled={disabled} onChange={(e) => set({ [key]: e.target.checked })} /></label>;

  return <form className="page edit-agent" onSubmit={save}>
    <h1>{agent ? `Edit ${agent.name}` : "New agent"}</h1>
    <div className="edit-main">
      <label className="field">Name<input value={v.name} required maxLength={40} autoFocus={!agent} data-testid="agent-name"
        placeholder="Expenses" onChange={(e) => set({ name: e.target.value })} /></label>
      <label className="field">How it should work<textarea value={v.instructions} rows={4} maxLength={2000}
        placeholder="Which files to use, what to check, how you like it done" onChange={(e) => set({ instructions: e.target.value })} /></label>
      {v.use_pc && <div className="field" role="group" aria-label="Apps it may use"><span>Apps it may use</span>
        <div className="chips">
          {v.apps.map((a) => <span key={a} className="chip">{a}<button type="button" aria-label={`Remove ${a}`}
            onClick={() => set({ apps: v.apps.filter((x) => x !== a) })}><Icon name="close" size={12} /></button></span>)}
          {adding ? <span className="app-picker">
            <input value={app} autoFocus aria-label="App name" placeholder="App name" maxLength={60} onChange={(e) => setApp(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") { e.preventDefault(); addApp(matches[0] ?? app); }
                if (e.key === "Escape") { setApp(""); setAdding(false); }
              }} onBlur={() => setAdding(false)} />
            <ul>{installed === null ? <li className="muted">Finding your apps</li>
              : matches.length ? matches.map((a) => <li key={a}><button type="button" onMouseDown={(e) => { e.preventDefault(); addApp(a); }}>{a}</button></li>)
              : <li className="muted">{wanted ? "Press Enter to add this name" : "No apps found"}</li>}</ul>
          </span> : <button type="button" className="outline" onClick={() => setAdding(true)}>Add an app</button>}
        </div>
        {v.apps.length === 0 && <span className="muted">No list means any app Raven can operate.</span>}
      </div>}
      {v.use_pc && <fieldset className="field"><legend>Mouse and typing speed</legend><div className="segments">
        {(["deliberate", "balanced", "fast"] as const).map((s) => <label key={s}><input type="radio" name="speed" checked={v.speed === s}
          onChange={() => set({ speed: s })} />{s.charAt(0).toUpperCase() + s.slice(1)}</label>)}</div></fieldset>}
      {error && <p className="notice bad" role="alert">{error}</p>}
      <div className="actions">
        <button className="primary" disabled={busy || !v.name.trim()} data-testid="save-agent">{agent ? "Save changes" : "Create agent"}</button>
        <button type="button" onClick={onDone}>Cancel</button>
        {agent && <button type="button" className="danger" disabled={busy} onClick={() => remove.current?.showModal()}>Delete agent</button>}
      </div>
    </div>
    <div className="edit-side">
      <h2>What it may do</h2>
      {toggle("use_pc", "Control apps on this PC", status?.desktop_control ? "Click and type in the apps on the left" : "Not available in this version of Raven")}
      {toggle("use_chrome", "Use Chrome", v.use_chrome ? (status?.browser?.connected ? "The Raven extension is connected" : "Connect the Raven extension to use tabs directly") : "Off for this agent")}
      {toggle("read_files", "Read files I attach", "Word, PDF and Excel")}
      {toggle("background", "Work in the background", v.use_pc ? "Only for jobs that need no mouse. Turn off PC control first." : "Doesn't wait for the PC", v.use_pc)}
      <h2>Always yours</h2>
      <p><strong>Passwords, payments, sending, deleting</strong><span>No agent can be given these. Raven stops and shows you where to click.</span></p>
    </div>
    <dialog ref={remove} aria-label="Delete agent"><h2>Delete {agent?.name}?</h2>
      <p className="muted">Its past tasks stay in History. The agent itself can't be brought back.</p>
      <div className="actions"><button type="button" onClick={() => remove.current?.close()}>Keep it</button>
        <button type="button" className="danger" disabled={busy} onClick={() => void destroy()}>Delete agent</button></div></dialog>
  </form>;
}
