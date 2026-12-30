import { useEffect, useRef, useState, type FormEvent } from "react";
import type { TaskSteps, Work } from "./global";
import { detailOf, stepsText, ThisPC, took, type Run } from "./cards";
import { clock } from "./work";

interface Props { taskId: string; tasks: Work[]; busy: boolean; run: Run; onOpen: (chatId: string) => void; onClose: () => void }

const ENDED: Record<string, string> = { completed: "Finished", failed: "Didn't finish", cancelled: "Stopped" };

export function TaskDetails({ taskId, tasks, busy, run, onOpen, onClose }: Props) {
  const [info, setInfo] = useState<TaskSteps | null>(null);
  const [problem, setProblem] = useState("");
  const [words, setWords] = useState("");
  const end = useRef<HTMLLIElement>(null);
  const work = tasks.find((t) => t.id === taskId);
  const active = !!work;

  useEffect(() => {
    let off = false;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      const r = await window.raven.taskSteps(taskId).catch(() => null);
      if (off) return;
      if (r?.ok) { setInfo(r.data); setProblem(""); } else setProblem(r ? r.error.message : "Raven's service didn't answer.");
      if (active || !r?.ok) timer = setTimeout(() => void poll(), 1000);
    };
    void poll();
    return () => { off = true; clearTimeout(timer); };
  }, [taskId, active]);

  const count = info?.steps.length ?? 0;
  useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [count]);

  if (!info) return <div className="details"><section className="details-main"><header><h2 className="big">{problem || "One moment"}</h2>
    <button type="button" className="text" onClick={onClose}>Close</button></header></section></div>;

  const real = info.steps.filter((s) => s.state !== "you");
  const missed = real.filter((s) => s.state === "missed").length;
  const running = work?.state === "using_pc" || work?.state === "background";
  const name = info.agent_name ?? "Any agent";
  const time = work ? (work.elapsed_s !== null ? `, ${clock(work.elapsed_s)} so far` : "") : `, ${took(info.seconds)}`;

  function tell(e: FormEvent) {
    e.preventDefault();
    const text = words.trim();
    if (!text) return;
    run(async () => {
      const r = await window.raven.steerTask(taskId, text);
      if (r.ok) setWords("");
      return r;
    });
  }

  return <div className="details" data-testid="task-details">
    <section className="details-main" aria-label="Task details">
      <header><h2 className="big">{info.goal}</h2><button type="button" className="text" onClick={onClose} autoFocus>Close</button></header>
      <p className="muted">{name}{time}. {stepsText(real.length, missed)}.</p>
      <ol className="trail">
        {info.steps.map((s, i) => <li key={i} className={s.state}><time>{new Date(s.at).toLocaleTimeString([], { hour12: false })}</time>
          <span><span>{s.text}</span>{s.note && <span className="note">{s.note}</span>}</span></li>)}
        <li ref={end} className={work ? work.state : info.status}><time /><span>
          <span>{work ? detailOf(work, tasks) : ENDED[info.status] ?? "Ended"}</span>
          {work ? running && <span className="note now">Now</span> : info.status === "failed" && info.reason && <span className="note">{info.reason}</span>}</span></li>
      </ol>
      {running && <form className="tell" onSubmit={tell}><label className="sr-only" htmlFor="tell">Tell {name} something</label>
        <input id="tell" value={words} maxLength={8000} placeholder={`Tell ${name} something while it works`} onChange={(e) => setWords(e.target.value)} />
        {words.trim() && <button className="primary" disabled={busy}>Tell it</button>}</form>}
      <span className="actions">
        {running && <button type="button" disabled={busy} onClick={() => run(() => window.raven.controlTask(taskId, "pause"))}>Pause</button>}
        {work?.state === "paused" && <button type="button" className="primary" disabled={busy} onClick={() => run(() => window.raven.controlTask(taskId, "resume"))}>Resume</button>}
        {work && <button type="button" className="danger" disabled={busy} onClick={() => run(() => window.raven.controlTask(taskId, "cancel"))}>{work.state === "waiting" ? "Remove" : "Stop"}</button>}
        <button type="button" className={work?.state === "needs_you" ? "primary" : ""} onClick={() => onOpen(info.chat_id)}>{work?.state === "needs_you" ? "Show me" : "Open the chat"}</button>
      </span>
    </section>
    <ThisPC user={tasks.find((t) => t.state === "using_pc")} busy={busy} run={run} onOpen={onOpen} />
  </div>;
}
