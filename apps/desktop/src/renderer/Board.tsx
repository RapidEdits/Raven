import { useState } from "react";
import type { Agent, Finished, Overview, Work } from "./global";
import { Actions, detailOf, Dot, took, type Run } from "./cards";
import { colorOf, hasActions, keyOf, loadLayout } from "./layout";

export type Days = "today" | "week" | "all";

interface Props { overview: Overview; finished: Finished[]; agent: string; days: Days; busy: boolean; run: Run;
  onDetails: (taskId: string) => void; onOpen: (chatId: string) => void }

function within(iso: string, days: Days): boolean {
  if (days === "all") return true;
  const from = new Date();
  from.setHours(0, 0, 0, 0);
  if (days === "week") from.setDate(from.getDate() - 6);
  return new Date(iso) >= from;
}

export function Board({ overview, finished, agent, days, busy, run, onDetails, onOpen }: Props) {
  const [layout] = useState(loadLayout);
  const [dragging, setDragging] = useState<string | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const { tasks, agents } = overview;
  const mine = <T extends { agent_id: string | null }>(list: T[]) => list.filter((t) => !agent || keyOf(t.agent_id) === agent);
  const of = (...states: Work["state"][]) => mine(tasks).filter((t) => states.includes(t.state));
  const next = of("waiting"), doing = of("using_pc", "background"), asking = of("needs_you", "paused");
  const done = mine(finished).filter((t) => within(t.finished_at, days));
  const name = (t: { agent_id: string | null; agent_name: string | null }) =>
    <span className="card-name"><Dot color={colorOf(layout, agents as Agent[], keyOf(t.agent_id))} /><strong>{t.agent_name ?? "Any agent"}</strong></span>;

  function drop(target: Work) {
    const id = dragging;
    setDragging(null);
    setOver(null);
    if (id && id !== target.id && target.position) run(() => window.raven.placeTask(id, target.position!));
  }

  const card = (t: Work) => <li key={t.id}>
    <button type="button" className={`card ${t.state}${dragging === t.id ? " lifted" : ""}${over === t.id && dragging !== t.id ? " target" : ""}`} data-task-id={t.id}
      onClick={() => onDetails(t.id)} {...(t.state === "waiting" && next.length > 1 ? {
        draggable: true,
        onDragStart: (e) => { e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", t.goal); setDragging(t.id); },
        onDragEnd: () => { setDragging(null); setOver(null); },
        onDragOver: (e) => { if (dragging) { e.preventDefault(); setOver(t.id); } },
        onDrop: (e) => { e.preventDefault(); e.stopPropagation(); drop(t); },
      } : {})}>
      {name(t)}<span className="card-task">{t.goal}</span><span className={`detail ${t.state}`}>{detailOf(t, tasks)}</span></button>
    {hasActions(t) && <Actions task={t} busy={busy} run={run} onOpen={onOpen} />}
  </li>;

  const column = (title: string, count: number, children: React.ReactNode, empty: string) => <section><h2>{title} <span>{count}</span></h2>
    {count ? <ul>{children}</ul> : <p className="muted">{empty}</p>}</section>;

  return <div className="board" data-testid="board">
    {column("Up next", next.length, <>{next.map(card)}{next.length > 1 && <li className="muted hint">Drag a card to change who goes next.</li>}</>, "Nobody is waiting for the PC.")}
    {column("Doing", doing.length, doing.map(card), "Nothing is running.")}
    {column("Needs you", asking.length, asking.map(card), "Nothing needs you.")}
    {column("Done", done.length, done.map((t) => <li key={t.id}><button type="button" className="card" data-task-id={t.id} onClick={() => onDetails(t.id)}>
      {name(t)}<span className="card-task">{t.goal}</span>
      <span className={t.status === "failed" ? "detail failed" : "detail free"}>{t.status === "failed" ? "Didn't finish, " : ""}{took(t.seconds)}
        {t.files ? `, ${t.files} file${t.files === 1 ? "" : "s"}` : ""}</span></button></li>), days === "today" ? "Nothing finished today." : "Nothing finished yet.")}
  </div>;
}
