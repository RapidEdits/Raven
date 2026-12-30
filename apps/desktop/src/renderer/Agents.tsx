import { useEffect, useRef, useState, type FormEvent } from "react";
import { Board, type Days } from "./Board";
import { Canvas } from "./Canvas";
import { Actions, detailOf } from "./cards";
import type { Agent, AgentValues, Finished, Overview, ServiceStatus, Work, WorkState } from "./global";
import { Icon } from "./Icons";
import { ANY } from "./layout";
import { TaskDetails } from "./TaskDetails";
import { agentName } from "./work";

const GROUPS: [WorkState, string][] = [
  ["needs_you", "Needs you"], ["using_pc", "Using the PC"], ["waiting", "Waiting for the PC"],
  ["background", "In the background"], ["paused", "Paused"],
];
const VIEWS = [["canvas", "Canvas"], ["board", "Board"], ["list", "List"]] as const;
type AgentsView = (typeof VIEWS)[number][0];
const VIEW_KEY = "raven.agentsView";

function uses(a: Agent): string {
  const parts = a.use_pc ? (a.apps.length ? a.apps : ["Any app on this PC"]) : [];
  return [...parts, ...(a.use_chrome ? ["Chrome"] : []), ...(a.read_files ? ["Attached files"] : [])].join(", ") || "Answers only";
}

type Props = { overview: Overview | null; status: ServiceStatus | null; refresh: () => Promise<void>; onOpen: (chatId: string) => void;
  /** Start a task for this agent (null: Any agent) in the Now view. */
  onGive: (agentId: string | null) => void; locked: boolean };

export function Agents({ overview, status, refresh, onOpen, onGive, locked }: Props) {
  const [view, setView] = useState<AgentsView>(() => VIEWS.find(([id]) => id === localStorage.getItem(VIEW_KEY))?.[0] ?? "canvas");
  const [customizing, setCustomizing] = useState(false);
  const [details, setDetails] = useState<string | null>(null);
  const [agent, setAgent] = useState("");
  const [days, setDays] = useState<Days>("today");
  const [finished, setFinished] = useState<Finished[]>([]);
  const [editing, setEditing] = useState<Agent | "new" | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const tasks = overview?.tasks ?? [];
  const last = `${overview?.last?.id} ${overview?.last?.finished_at}`;

  useEffect(() => {
    let off = false;
    void window.raven.finishedWork().then((r) => { if (r.ok && !off) setFinished(r.data); }).catch(() => undefined);
    return () => { off = true; };
  }, [last]);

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
  const act = (work: Parameters<typeof run>[0]) => void run(work);

  function show(id: AgentsView) {
    setView(id);
    setDetails(null);
    setCustomizing(false);
    localStorage.setItem(VIEW_KEY, id);
  }

  if (editing) return <EditAgent key={editing === "new" ? "new" : editing.id} agent={editing === "new" ? null : editing} status={status}
    onDone={() => { setEditing(null); void refresh(); }} />;

  const row = (t: Work) => <li key={t.id} className="work" data-task-id={t.id}>
    <span className="who">{agentName(t)}</span>
    <span className="what"><span title={t.goal}>{t.goal}</span><span className={`detail ${t.state}`}>{detailOf(t, tasks)}</span></span>
    <button type="button" className="text" onClick={() => setDetails(t.id)}>Details</button>
    <Actions task={t} busy={busy} run={act} onOpen={onOpen} />
  </li>;

  const newAgent = <button type="button" className="primary" onClick={() => setEditing("new")} data-testid="new-agent">New agent</button>;

  return <div className="agents-screen">
    <h1 className="sr-only">Agents</h1>
    {!customizing && <div className="agents-bar">
      <div className="view-switch" role="group" aria-label="View">{VIEWS.map(([id, name]) =>
        <button key={id} type="button" aria-pressed={view === id} data-testid={`view-${id}`} onClick={() => show(id)}>{name}</button>)}</div>
      <span className="actions">
        {view === "canvas" && <>{!details && <button type="button" disabled={!overview} data-testid="customize" onClick={() => setCustomizing(true)}>Customize</button>}{newAgent}</>}
        {view === "board" && <>
          {!details && <><label className="pick"><span className="sr-only">Agent</span><select value={agent} onChange={(e) => setAgent(e.target.value)}>
            <option value="">All agents</option>{overview?.agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}<option value={ANY}>Any agent</option></select><Icon name="down" size={13} /></label>
          <label className="pick"><span className="sr-only">Finished when</span><select value={days} onChange={(e) => setDays(e.target.value as Days)}>
            <option value="today">Today</option><option value="week">Last 7 days</option><option value="all">All</option></select><Icon name="down" size={13} /></label></>}
          <button type="button" className="primary" disabled={locked} onClick={() => onGive(agent && agent !== ANY ? agent : null)}>New task</button></>}
        {view === "list" && newAgent}
      </span>
    </div>}
    {error && <p className="notice bad" role="alert"><span>{error}</span><button type="button" className="text" onClick={() => setError("")}>Dismiss</button></p>}
    {details ? <TaskDetails key={details} taskId={details} tasks={tasks} busy={busy} run={act} onOpen={onOpen} onClose={() => setDetails(null)} />
      : !overview ? <p className="muted">Waiting for Raven's service</p>
      : view === "canvas" ? <Canvas overview={overview} finished={finished} customizing={customizing} busy={busy} locked={locked} run={act}
        onDone={() => setCustomizing(false)} onDetails={setDetails} onOpen={onOpen} onGive={onGive} onEdit={setEditing} />
      : view === "board" ? <Board overview={overview} finished={finished} agent={agent} days={days} busy={busy} run={act} onDetails={setDetails} onOpen={onOpen} />
      : <div className="agents-page">
        <div className="agents-work">
          <p className="muted">One agent uses the PC at a time. The rest wait their turn or work in the background.</p>
          {GROUPS.map(([state, title]) => {
            const group = tasks.filter((t) => t.state === state);
            return group.length > 0 && <section key={state}><h2>{title}</h2><ul className="rows">{group.map(row)}</ul></section>;
          })}
          {tasks.length === 0 && <p className="quiet">Nothing is running. Give an agent a task from Now or from the notch.</p>}
        </div>
        <aside className="roster" aria-label="Your agents">
          <div className="roster-head"><h2>Your agents</h2></div>
          <ul>
            {overview.agents.map((a) => <li key={a.id}><span><strong>{a.name}</strong><span title={uses(a)}>{uses(a)}</span></span>
              <button type="button" className="text" aria-label={`Edit ${a.name}`} onClick={() => setEditing(a)}>Edit</button></li>)}
            <li><span><strong>Any agent</strong><span>Everything you allow in Settings</span></span><span className="muted">Built in</span></li>
          </ul>
        </aside>
      </div>}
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
