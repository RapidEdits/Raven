import { StrictMode, useCallback, useEffect, useLayoutEffect, useRef, useState, type DragEvent, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import type { AttachedFile, Overview, VoiceStatus, Work } from "./global";
import { Icon, RavenMark } from "./Icons";
import { agentName, ask, clock, firstLine, frameUrl, shorten, upNext } from "./work";
import "./notch.css";

/** Width, height and bottom corner radius of every state, from the approved drawings. */
const SHAPES = {
  tucked: [140, 5, 4],
  resting: [172, 32, 14],
  open: [572, 166, 26],
  listening: [430, 38, 16],
  working: [340, 36, 16],
  watching: [640, 226, 26],
  needs: [600, 76, 26],
  paused: [600, 76, 26],
  done: [340, 36, 16],
  drop: [440, 116, 26],
} as const;
type View = keyof typeof SHAPES;

const FRESH_MS = 30 * 60_000; // an old waiting or paused task stays in the window, not over the user's screen
const DONE_MS = 6000;
const LEAVE_MS = 150;

const fresh = (t: Work) => Date.now() - Date.parse(t.updated_at) < FRESH_MS;

function Notch() {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [desktop, setDesktop] = useState(false);
  const [ready, setReady] = useState(true);
  const [voice, setVoice] = useState<VoiceStatus | null>(null);
  const [inside, setInside] = useState(false);
  const [pinned, setPinned] = useState(false); // opened from the keyboard, or being typed into
  const [dragging, setDragging] = useState(false);
  const [tucked, setTucked] = useState(false);
  const [done, setDone] = useState<Overview["last"]>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState("");
  const [agent, setAgent] = useState<string | null>(null);
  const [pending, setPending] = useState<{ chatId: string; files: AttachedFile[] } | null>(null); // files wait here for the words
  const input = useRef<HTMLInputElement>(null);
  const lastSeen = useRef<string | null | undefined>(undefined);

  const refresh = useCallback(async () => {
    const r = await window.raven.overview();
    if (!r.ok) return setReady(false);
    setReady(true);
    setOverview(r.data);
    if (r.data.front_fills_screen !== null) setTucked(r.data.front_fills_screen);
    const last = r.data.last;
    const id = last ? `${last.id}${last.finished_at}` : null;
    if (lastSeen.current !== undefined && id && id !== lastSeen.current) setDone(last);
    lastSeen.current = id;
  }, []);

  const active = !!overview?.tasks.length;
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    let off = false;
    const poll = async () => {
      await refresh().catch(() => undefined);
      if (!off) timer = setTimeout(poll, active || inside ? 500 : 1500);
    };
    void poll();
    return () => { off = true; clearTimeout(timer); };
  }, [refresh, active, inside]);

  useEffect(() => {
    void window.raven.status().then((r) => r.ok && setDesktop(!!r.data.desktop_control));
  }, [ready]);

  const mic = !!voice?.listening || !!voice?.opening;
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    let off = false;
    const poll = async () => {
      const r = await window.raven.voice("status").catch(() => null);
      if (off) return;
      setVoice(r?.ok ? r.data : null);
      timer = setTimeout(poll, r?.ok && (r.data.listening || r.data.opening) ? 100 : 1500);
    };
    void poll();
    return () => { off = true; clearTimeout(timer); };
  }, [mic]);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    const offHover = window.raven.onNotchHover((now) => {
      clearTimeout(timer);
      if (now) setInside(true);
      else timer = setTimeout(() => { setInside(false); setDragging(false); }, LEAVE_MS);
    });
    const offOpen = window.raven.onNotchOpen(() => {
      setPinned(true);
      setTimeout(() => input.current?.focus(), 60);
    });
    const blur = () => setPinned(false);
    window.addEventListener("blur", blur);
    return () => { clearTimeout(timer); offHover(); offOpen(); window.removeEventListener("blur", blur); };
  }, []);

  useEffect(() => {
    if (!done) return;
    if (inside) return; // being read
    const timer = setTimeout(() => setDone(null), DONE_MS);
    return () => clearTimeout(timer);
  }, [done, inside]);

  useEffect(() => {
    if (!error) return;
    const timer = setTimeout(() => setError(""), 7000);
    return () => clearTimeout(timer);
  }, [error]);

  const tasks = overview?.tasks ?? [];
  const needs = tasks.find((t) => t.state === "needs_you" && fresh(t));
  const working = tasks.find((t) => t.state === "using_pc") ?? tasks.find((t) => t.state === "background");
  const paused = tasks.find((t) => t.state === "paused" && fresh(t));
  const driving = tasks.some((t) => t.state === "using_pc" && t.mode === "desktop");
  const open = inside || pinned || !!error;

  const view: View = dragging ? "drop"
    : overview?.behind_notch && !open && !pending ? "tucked" // Raven's window already shows all of this
    : mic && (voice?.partial || voice?.opening || !working) && !(open && working) ? "listening"
    : needs ? "needs"
    : working ? (inside || pinned ? "watching" : "working")
    : done && !pinned ? "done"
    : paused && !pinned ? (open ? "paused" : "working")
    : open || pending ? "open"
    : tucked ? "tucked" : "resting";

  async function run(work: () => Promise<{ ok: boolean; error?: { message: string } }>) {
    if (busy) return;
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

  /** A chat for this agent; one that already holds files is used again. */
  async function chat() {
    if (pending) return { ok: true as const, data: { id: pending.chatId } };
    return window.raven.createChat(agent);
  }

  const send = () => run(async () => {
    const text = draft.trim();
    if (!text) return { ok: true };
    const c = await chat();
    if (!c.ok) return c;
    const r = await window.raven.sendMessage(c.data.id, text, desktop ? "desktop" : "act");
    if (r.ok) {
      setDraft("");
      setPending(null);
      setPinned(false);
      input.current?.blur();
    }
    return r;
  });

  const talk = () => run(async () => {
    if (mic) return window.raven.voice("stop");
    const c = await chat();
    if (!c.ok) return c;
    const r = await window.raven.voice("start", c.data.id, desktop ? "desktop" : "act");
    if (r.ok) { setVoice(r.data); setPending(null); setPinned(false); }
    else if (r.error.code === "voice_model_missing")
      return { ok: false, error: { message: "Talk needs a speech model. Get it in Raven's Settings." } };
    return r;
  });

  const attach = (paths: string[]) => run(async () => {
    if (!paths.length) return { ok: true };
    const c = await chat();
    if (!c.ok) return c;
    let files = pending?.files ?? [];
    let problem = null;
    for (const path of paths) {
      const r = await window.raven.attachFile(c.data.id, path);
      if (r.ok) files = [...files.filter((f) => f.name !== r.data.name), r.data];
      else problem = r;
    }
    if (files.length) setPending({ chatId: c.data.id, files });
    setPinned(true);
    setTimeout(() => input.current?.focus(), 60);
    return problem ?? { ok: true };
  });

  function drop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    void attach([...e.dataTransfer.files].slice(0, 5).map(window.raven.pathOf));
  }

  const openRaven = (chatId?: string | null) => void window.raven.openRaven(chatId);

  const content: Record<View, () => ReactNode> = {
    tucked: () => null,
    resting: () => <div className="row"><RavenMark /><span className={ready ? "dot" : "dot bad"} title={ready ? "Raven is ready" : "Raven's service is not answering"} /></div>,
    open: () => <div className="open">
      <form className="bar" onSubmit={(e) => { e.preventDefault(); void send(); }}>
        <RavenMark />
        {pending?.files.map((f) => <span key={f.id} className="file" title={f.name}>{shorten(f.name, 18)}
          <button type="button" aria-label={`Remove ${f.name}`} onClick={() => void run(async () => {
            const r = await window.raven.removeFile(f.id);
            if (r.ok) setPending((p) => {
              const files = p?.files.filter((x) => x.id !== f.id) ?? [];
              return p && files.length ? { ...p, files } : null;
            });
            return r;
          })}><Icon name="close" size={11} /></button></span>)}
        <input ref={input} value={draft} maxLength={8000} aria-label="Tell Raven what to do" data-testid="notch-input"
          placeholder={pending ? "What should Raven do with it?" : "Tell Raven what to do"}
          onFocus={() => setPinned(true)} onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Escape") { setPinned(false); setPending(null); e.currentTarget.blur(); } }} />
        <button type="button" className="round" aria-label="Attach a file" title="Word, PDF or Excel" disabled={busy}
          onClick={() => void window.raven.chooseFile().then((r) => { if (r.ok && r.data) void attach([r.data]); })}><Icon name="attach" size={15} /></button>
        {draft.trim()
          ? <button className="primary" disabled={busy}><Icon name="send" size={14} />Send</button>
          : <button type="button" className="primary" disabled={busy} onClick={() => void talk()} data-testid="notch-talk"><Icon name="mic" size={14} />Talk</button>}
      </form>
      <div className="agents" role="radiogroup" aria-label="Agent">
        {[{ id: null, name: "Any agent" }, ...(overview?.agents ?? [])].map((a) =>
          <button key={a.id ?? "any"} type="button" role="radio" aria-checked={agent === a.id} disabled={!!pending}
            title={pending ? "The file is already with this agent" : a.name} onClick={() => setAgent(a.id)}>{shorten(a.name, 22)}</button>)}
      </div>
      <div className="foot">
        {error ? <span className="bad-text" role="alert" title={error}>{error}</span>
          : <span title={firstLine(overview?.last?.text)}>{!ready ? "Raven's service is not answering." : firstLine(overview?.last?.text) || "Nothing done yet."}</span>}
        <button type="button" className="link" onClick={() => openRaven()}>Open Raven</button>
      </div>
    </div>,
    listening: () => <div className="row">
      <RavenMark />
      <span className="grow">{voice?.partial || (voice?.opening ? "Opening the microphone" : voice?.loading ? "Listening, still getting ready" : "Listening")}</span>
      {inside ? <button type="button" className="link" disabled={busy} onClick={() => void talk()}>Mute</button>
        : <Bars level={voice?.listening ? voice.level ?? 0 : 0} />}
    </div>,
    working: () => {
      const t = working ?? paused;
      return <div className="row" role="status"><RavenMark />
        <span className="grow strong">{working ? working.label ?? "Working" : `Paused${paused?.label ? `, ${paused.label}` : ""}`}</span>
        {mic && <span className="mic-on" title="The microphone is on"><Icon name="mic" size={13} /></span>}
        {t?.elapsed_s != null && <span className="time">{clock(t.elapsed_s)}</span>}
      </div>;
    },
    watching: () => working && <div className="watching">
      <Screen taskId={working.id} label={working.label} />
      <div className="side">
        <b className="agent">{agentName(working)}</b>
        <strong className="goal" title={working.goal}>{working.goal}</strong>
        <span className="step">{working.label ?? "Working"}{working.elapsed_s !== null && `, ${clock(working.elapsed_s)}`}</span>
        {error ? <span className="next bad-text" role="alert">{error}</span>
          : upNext(tasks).length > 0 && <span className="next">Next: {upNext(tasks).slice(0, 2).join(", then ")}</span>}
        <span className="actions">
          <button type="button" disabled={busy} onClick={() => void run(() => window.raven.controlTask(working.id, "pause"))}><Icon name="pause" size={13} />Pause</button>
          <button type="button" className="stop" disabled={busy} onClick={() => void run(() => window.raven.controlTask(working.id, "cancel"))}><Icon name="stop" size={13} />Stop</button>
          <button type="button" className="link" onClick={() => openRaven(working.chat_id)}>Open</button>
        </span>
      </div>
    </div>,
    needs: () => {
      if (!needs) return null;
      const q = ask(needs);
      return <div className="ask" role="alert"><RavenMark />
        <span className="grow"><strong title={q.title}>{q.title}</strong><span className={error ? "bad-text" : ""} title={q.hint}>{error || q.hint}</span></span>
        {q.skip && <button type="button" disabled={busy} onClick={() => void run(() => window.raven.skipStep(needs.id))}>Skip this</button>}
        {q.yes ? <button type="button" className="primary" disabled={busy} onClick={() => void run(() => q.approval
          ? window.raven.approveTask(needs.id, "approve") : window.raven.controlTask(needs.id, "resume"))}>{q.yes}</button>
          : <button type="button" className="primary" onClick={() => openRaven(needs.chat_id)}>Open Raven</button>}
      </div>;
    },
    paused: () => paused && <div className="ask"><RavenMark />
      <span className="grow"><strong title={paused.goal}>{paused.goal}</strong><span className={error ? "bad-text" : ""}>{error || `Paused${paused.label ? `, ${paused.label}` : ""}`}</span></span>
      <button type="button" className="stop" disabled={busy} onClick={() => void run(() => window.raven.controlTask(paused.id, "cancel"))}>Stop</button>
      <button type="button" className="primary" disabled={busy} onClick={() => void run(() => window.raven.controlTask(paused.id, "resume"))}>Resume</button>
    </div>,
    done: () => {
      if (!done) return null;
      const file = done.artifacts[0];
      return <div className="row" role="status">
        <span className={done.status === "completed" ? "ok" : "bad-text"}><Icon name={done.status === "completed" ? "check" : "close"} size={16} /></span>
        <span className="grow strong" title={firstLine(done.text)}>{firstLine(done.text) || "Done"}</span>
        <button type="button" className="link" onClick={() => {
          setDone(null);
          if (file) void run(() => window.raven.openDocument(file.id, file.version, "app"));
          else openRaven(done.chat_id);
        }}>{file ? "Open file" : "Open"}</button>
      </div>;
    },
    drop: () => <div className="drop"><strong>Drop it here for Raven</strong><span>Word, PDF or Excel</span></div>,
  };

  return <div className="stage" onDragEnter={(e) => { e.preventDefault(); if (e.dataTransfer.types.includes("Files")) setDragging(true); }}
    onDragOver={(e) => e.preventDefault()} onDrop={drop}>
    <Shell view={view} driving={driving}>{content[view]()}</Shell>
  </div>;
}

/** Draws the shape and moves between states: the shape springs open, words follow; closing, words leave first. */
function Shell({ view, driving, children }: { view: View; driving: boolean; children: ReactNode }) {
  const [shown, setShown] = useState(view);
  const old = useRef<ReactNode>(null);
  const leaving = shown !== view;
  const grows = SHAPES[view][0] * SHAPES[view][1] > SHAPES[shown][0] * SHAPES[shown][1];
  if (!leaving) old.current = children;
  useEffect(() => {
    if (!leaving) return;
    const timer = setTimeout(() => setShown(view), 100);
    return () => clearTimeout(timer);
  }, [leaving, view]);

  const [width, height, radius] = SHAPES[leaving && !grows ? shown : view];
  useLayoutEffect(() => {
    void window.raven.notchShape({ width, height, driving });
  }, [width, height, driving]);

  return <div className={`notch ${view}${leaving ? " leaving" : ""}${grows || !leaving && width > 300 ? " opening" : ""}`}
    style={{ width, height, "--r": `${radius}px` } as React.CSSProperties} data-testid="notch" data-view={view}>
    <div className="clip"><div key={shown} className="content" style={{ width: SHAPES[shown][0], height: SHAPES[shown][1] }}>
      {leaving ? old.current : children}</div></div>
  </div>;
}

function Screen({ taskId, label }: { taskId: string; label: string | null }) {
  const [frame, setFrame] = useState<string | null>(null);
  useEffect(() => {
    let off = false;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      const r = await window.raven.liveScreen().catch(() => null);
      if (off) return;
      setFrame(r?.ok && r.data.task_id === taskId ? r.data.frame : null);
      timer = setTimeout(poll, 250);
    };
    void poll();
    return () => { off = true; clearTimeout(timer); };
  }, [taskId]);
  return <div className="screen">{frame ? <img src={frameUrl(frame)} alt="Your screen as Raven sees it" />
    : <span>{label === "Preparing" ? "Getting ready" : "This task is not using the screen"}</span>}</div>;
}

const REST = [.25, .4, .7, .5, 1, .8, .95, .55, .75, .45, .3];
/** Bars follow the real microphone level, so they stay flat when nothing is heard. */
function Bars({ level }: { level: number }) {
  return <span className="bars" aria-hidden="true">{REST.map((h, i) =>
    <i key={i} style={{ transform: `scaleY(${Math.max(.12, Math.min(1, level * h * (1.1 + .3 * Math.sin(i * 2 + level * 20))))})` }} />)}</span>;
}

createRoot(document.getElementById("root")!).render(<StrictMode><Notch /></StrictMode>);
