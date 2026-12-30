// Pieces the canvas, the board, the list and the task details share.
import type { Work } from "./global";
import { useScreen } from "./LiveView";
import { agentName, ask, clock, frameUrl } from "./work";

const PLACES = ["", "Next", "Second in line", "Third in line", "Fourth in line", "Fifth in line"];

export type Run = (work: () => Promise<{ ok: boolean; error?: { message: string } }>) => void;

export function detailOf(t: Work, tasks: Work[]): string {
  const user = tasks.find((o) => o.state === "using_pc");
  const label = t.label && t.label.charAt(0).toUpperCase() + t.label.slice(1);
  if (t.state === "needs_you") return ask(t).title;
  if (t.state === "waiting") return t.position === 1 && user ? `Next, after ${agentName(user)}` : PLACES[t.position ?? 0] ?? `Number ${t.position} in line`;
  if (t.state === "paused") return label && !/^paus/i.test(label) ? `Paused, ${label.charAt(0).toLowerCase()}${label.slice(1)}` : "Paused";
  return `${label ?? "Working"}${t.elapsed_s !== null ? `, ${clock(t.elapsed_s)}` : ""}`;
}

export const stepsText = (steps: number, missed: number) =>
  `${steps} step${steps === 1 ? "" : "s"}${missed ? `, ${missed} didn't work` : ""}`;

export function took(seconds: number): string {
  return seconds < 90 ? `${seconds} s` : seconds < 5400 ? `${Math.round(seconds / 60)} min` : `${Math.round(seconds / 3600)} h`;
}

export const Dot = ({ color }: { color: string }) => <i className="agent-dot" style={{ background: color }} />;

/** What the user can do about a task right now. */
export function Actions({ task: t, busy, run, onOpen }: { task: Work; busy: boolean; run: Run; onOpen: (chatId: string) => void }) {
  const control = (action: "pause" | "cancel" | "resume") => () => run(() => window.raven.controlTask(t.id, action));
  return <span className="actions">
    {t.state === "needs_you" && <><button type="button" className="primary" onClick={() => onOpen(t.chat_id)}>Show me</button>
      {ask(t).skip && <button type="button" disabled={busy} onClick={() => run(() => window.raven.skipStep(t.id))}>Skip</button>}</>}
    {t.state === "using_pc" && <><button type="button" disabled={busy} onClick={control("pause")}>Pause</button>
      <button type="button" onClick={() => onOpen(t.chat_id)}>Watch</button></>}
    {t.state === "waiting" && <><button type="button" disabled={busy} onClick={control("cancel")}>Remove</button>
      <button type="button" disabled={busy || t.position === 1} onClick={() => run(() => window.raven.runFirst(t.id))}>Run first</button></>}
    {t.state === "background" && <><button type="button" className="danger" disabled={busy} onClick={control("cancel")}>Stop</button>
      <button type="button" onClick={() => onOpen(t.chat_id)}>Open</button></>}
    {t.state === "paused" && <><button type="button" disabled={busy} onClick={control("resume")}>Resume</button>
      <button type="button" className="danger" disabled={busy} onClick={control("cancel")}>Stop</button></>}
  </span>;
}

/** The PC itself: its live picture and who has the mouse. */
export function ThisPC({ user, busy, run, onOpen }: { user: Work | undefined; busy: boolean; run: Run; onOpen: (chatId: string) => void }) {
  const sight = user?.mode === "desktop";
  const screen = useScreen(sight ? user.id : null, sight);
  const live = sight && !!screen?.live;
  return <section className="this-pc" aria-label="This PC">
    <header><strong>This PC</strong><span className={live ? "live" : "muted"}>{live ? "Live" : user && !sight ? "" : screen?.note ?? ""}</span></header>
    <div className="screen">{screen && (sight || !user) ? <img src={frameUrl(screen.frame)} alt="Your screen as Raven sees it" draggable={false} />
      : <p>{user ? sight ? "The picture starts when Raven looks at the screen." : `${agentName(user)} is working in Chrome, so there is no picture of the screen.`
        : "The live picture shows here while an agent uses the PC."}</p>}</div>
    <footer><span className="muted">{user ? sight ? `${agentName(user)} has the mouse and keyboard` : `${agentName(user)} has its turn` : "Nobody is using it"}</span>
      {user && <Actions task={user} busy={busy} run={run} onOpen={onOpen} />}</footer>
  </section>;
}
