// Words both the notch and the window use for what Raven is doing.
import type { Work } from "./global";

const DONE: Record<string, [string, string]> = {
  desktop_blender_asset: ["Built the Blender asset", "The Blender build failed"],
  desktop_launch: ["Opened", "Couldn't open"],
  desktop_open_url: ["Opened", "Couldn't open"],
  desktop_focus: ["Switched app", "Couldn't switch app"],
  desktop_plan: ["Ran a few steps", "Stopped partway through its steps"],
  desktop_type: ["Typed the text", "Couldn't type there"],
  desktop_key: ["Pressed keys", "Couldn't press those keys"],
  desktop_click: ["Clicked", "Couldn't click that"],
  desktop_mouse: ["Used the mouse", "That mouse action didn't work"],
  desktop_check_text: ["Checked the result", "Couldn't check the result"],
  desktop_verify_text: ["Checked the text", "Couldn't check the text"],
  desktop_show: ["Pointed at it", "Couldn't point at it"],
  desktop_annotate: ["Marked the screen", "Couldn't mark the screen"],
  desktop_hand_over: ["Handed a step to you", "Couldn't mark your step"],
  desktop_ae_script: ["Edited in After Effects", "The After Effects edit failed"],
  desktop_blender: ["Edited in Blender", "The Blender edit failed"],
  navigate: ["Opened", "Couldn't open"],
  fill_element: ["Filled a field", "Couldn't fill the field"],
  click_element: ["Clicked in Chrome", "Couldn't click that in Chrome"],
  extract_table: ["Read a table", "Couldn't read the table"],
};
// Looking around happens between nearly every step, so it is not worth a line of its own.
const QUIET = new Set(["desktop_observe", "desktop_windows", "observe_page", "scroll_page", "wait_for"]);

export interface Step { text: string; ok: boolean; count: number }

/** The service logs steps as "tool target -> status (code)". Anything else is already a sentence. */
export function readSteps(lines: string[]): Step[] {
  const steps: Step[] = [];
  for (const line of lines) {
    const match = /^(\w+) (.*?) ?-> (\w+)/.exec(line);
    let text = line.charAt(0).toUpperCase() + line.slice(1);
    let ok = true;
    if (match) {
      const [, tool = "", target = "", status] = match;
      if (QUIET.has(tool)) continue;
      ok = status === "succeeded" || status === "waiting";
      const words = DONE[tool];
      text = words ? words[ok ? 0 : 1] : `${tool.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase())}${ok ? "" : " didn't work"}`;
      if (words?.[0] === "Opened") text += ` ${place(target)}`;
    }
    const last = steps.at(-1);
    if (last && last.text === text) last.count++;
    else steps.push({ text, ok, count: 1 });
  }
  return steps;
}

function place(target: string): string {
  try {
    return new URL(target).hostname.replace(/^www\./, "");
  } catch {
    return target || "it";
  }
}

export const agentName = (work: { agent_name: string | null }) => work.agent_name ?? "Any agent";

export function clock(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** The first line worth showing of a reply, without its markdown. */
export function firstLine(text: string | null | undefined): string {
  return (text ?? "").split(/\r?\n/).map((l) => l.replace(/^[\s#>*+-]+|[*`_]{1,2}/g, "").trim()).find(Boolean) ?? "";
}

/** "Next: Email drafts, then Study notes" from the line for the PC. */
export function upNext(tasks: Work[]): string[] {
  return tasks.filter((t) => t.state === "waiting").map((t) => t.agent_name ?? `"${shorten(t.goal, 34)}"`);
}

export const shorten = (text: string, max: number) => (text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text);

/** What the user is being asked, whichever kind of wait it is. */
export function ask(work: Work): { title: string; hint: string; yes: string | null; skip: boolean; approval: boolean } {
  const wait = work.waiting;
  const text = (v: unknown) => (typeof v === "string" ? v.trim() : "");
  if (wait?.kind === "approval") {
    return { title: text(wait.detail?.summary) || text(wait.reason) || "Raven needs your approval",
      hint: "Raven asks before it does this.", yes: "Approve", skip: true, approval: true };
  }
  if (wait?.kind === "payment") {
    return { title: "The payment page is ready", hint: "Paying is yours. Raven stops here.", yes: null, skip: false, approval: false };
  }
  return { title: text(wait?.reason) || "Raven needs you for a step",
    hint: text(wait?.detail?.hint) || "Finish it in Chrome, then tell Raven.", yes: "I've done it", skip: true, approval: false };
}

/** Raven's desktop frame, polled while it is on show. */
export const frameUrl = (jpeg: string) => `data:image/jpeg;base64,${jpeg}`;
