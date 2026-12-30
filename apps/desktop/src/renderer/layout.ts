// Where the cards and lines of the agent canvas go. Pure geometry plus the saved arrangement; Canvas.tsx draws it.
import type { Agent, Work } from "./global";

export type Size = "s" | "m" | "l";
export interface Show { now: boolean; task: boolean; steps: boolean; last: boolean }
export interface Look { color?: string; size?: Size; show?: Partial<Show>; hidden?: boolean; group?: string }
export interface Group { id: string; name: string; color: string }
export interface Point { x: number; y: number }
export interface Layout { pos: Record<string, Point>; looks: Record<string, Look>; groups: Group[] }

export const COLORS: [string, string][] = [["#5fb8b2", "Teal"], ["#e3c567", "Yellow"], ["#d88fb8", "Pink"],
  ["#a99be8", "Purple"], ["#e08a6d", "Coral"], ["#9aa3ad", "Grey"]];
const SHOW: Show = { now: true, task: true, steps: false, last: false };
const WIDTH: Record<Size, number> = { s: 220, m: 268, l: 340 };
const PC_WIDTH: Record<Size, number> = { s: 400, m: 520, l: 660 };
const LINES: Record<Size, number> = { s: 1, m: 2, l: 3 };
const GAP = 16;
const COLUMN_GAP = 60;
const HEAD = 29;
export const ACTIONS = 44;
export const TABS = "tabs";
export const PC = "pc";
export const ANY = "any";

export const EMPTY: Layout = { pos: {}, looks: {}, groups: [] };
const KEY = "raven.canvas";

export function loadLayout(): Layout {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "null") as Partial<Layout> | null;
    return { pos: saved?.pos ?? {}, looks: saved?.looks ?? {}, groups: Array.isArray(saved?.groups) ? saved.groups : [] };
  } catch {
    return EMPTY;
  }
}
export const saveLayout = (layout: Layout) => localStorage.setItem(KEY, JSON.stringify(layout));

export const keyOf = (agentId: string | null) => agentId ?? ANY;
export const sizeOf = (layout: Layout, key: string): Size => layout.looks[key]?.size ?? "m";
export const showOf = (layout: Layout, key: string): Show => ({ ...SHOW, ...layout.looks[key]?.show });
export const linesOf = (layout: Layout, key: string) => LINES[sizeOf(layout, key)];

export function colorOf(layout: Layout, agents: Agent[], key: string): string {
  const own = layout.looks[key]?.color;
  if (own) return own;
  const index = agents.findIndex((a) => a.id === key);
  return key === ANY ? "#ffffff" : index < 0 ? "#9aa3ad" : COLORS[index % COLORS.length]![0];
}

export interface Box extends Point { w: number; h: number }
export interface Node extends Box { id: string; key: string; kind: "task" | "idle" | "pc" | "tabs"; name: string; task?: Work }
export interface Link { id: string; kind: "flow" | "wait"; d: string; from: Point; to: Point }
export interface Scene { nodes: Node[]; links: Link[]; heads: { text: string; x: number; y: number }[];
  groups: (Group & Box)[]; box: Box; free: { key: string; name: string }[] }

function cardHeight(layout: Layout, key: string): number {
  const show = showOf(layout, key);
  return 32 + 21 + (show.task ? 12 + 21 * linesOf(layout, key) : 0) + (show.now ? 31 : 0) + (show.steps ? 23 : 0) + (show.last ? 23 : 0);
}

const full = (n: Box & { task?: Work }) => n.h + (hasActions(n.task) ? ACTIONS : 0);
export const hasActions = (t?: Work) => t?.state === "needs_you" || t?.state === "paused";

export function arrange(tasks: Work[], agents: Agent[], layout: Layout, customizing: boolean): Scene {
  const custom = Object.keys(layout.pos).length > 0;
  const nodes: Node[] = [];
  const heads: Scene["heads"] = [];
  const hidden = (key: string) => !!layout.looks[key]?.hidden;
  // A hidden agent still shows up when it needs the user: nothing may wait unseen.
  const shown = tasks.filter((t) => !hidden(keyOf(t.agent_id)) || t.state === "needs_you");
  const of = (state: Work["state"]) => shown.filter((t) => t.state === state);
  const card = (t: Work): Node => {
    const key = keyOf(t.agent_id);
    return { id: t.id, key, kind: "task", name: t.agent_name ?? "Any agent", task: t, x: 0, y: 0,
      w: WIDTH[sizeOf(layout, key)], h: cardHeight(layout, key) };
  };
  const asking = of("needs_you").map(card), paused = of("paused").map(card), using = of("using_pc").map(card);
  const line = of("waiting").map(card), behind = of("background").map(card);
  const everyone = [...agents.map((a) => ({ key: a.id, name: a.name })), { key: ANY, name: "Any agent" }];
  const busy = new Set(tasks.map((t) => keyOf(t.agent_id)));
  const idle = everyone.filter((a) => !busy.has(a.key) && !hidden(a.key));
  const placed = idle.filter((a) => customizing || layout.pos[a.key]);

  const wide = (list: Node[], least: number) => Math.max(least, ...list.map((n) => n.w));
  const snake = line.map((n, i) => ({ n, row: Math.floor(i / 2), left: i % 4 === 1 || i % 4 === 2 }));
  const left = [...asking, ...paused, ...behind, ...snake.filter((s) => s.left).map((s) => s.n)];
  const right = [...using, ...snake.filter((s) => !s.left).map((s) => s.n)];
  const a = 0;
  const b = left.length ? wide(left, 0) + COLUMN_GAP : 0;
  const pcX = b + (right.length || behind.length ? wide(right, WIDTH.m) + 108 : 0);
  let bottomA = 0, bottomB = 0;
  const stack = (list: Node[], title: string, x: number, y: number): number => {
    if (!list.length) return y;
    heads.push({ text: title, x, y });
    y += HEAD;
    for (const n of list) { n.x = x; n.y = y; y += full(n) + GAP; }
    return y + 12;
  };
  bottomA = stack(paused, "Paused", a, stack(asking, "Needs you", a, 0));
  bottomB = stack(using, "Using the PC", b, 0);
  let y = Math.max(bottomA, bottomB);
  if (line.length) {
    y += y ? 10 : 0;
    heads.push({ text: "Waiting for the PC", x: line.length > 1 ? a : b, y });
    y += HEAD;
    for (let row = 0; row * 2 < line.length; row++) {
      const pair = snake.filter((s) => s.row === row);
      for (const s of pair) { s.n.x = s.left ? a : b; s.n.y = y; }
      y += Math.max(...pair.map((s) => s.n.h)) + 28;
    }
  }
  let tabs: Node | null = null;
  if (behind.length) {
    y += y ? 6 : 0;
    const first = y + HEAD;
    y = stack(behind, "In the background", a, y);
    tabs = { id: TABS, key: TABS, kind: "tabs", name: "Raven's Chrome tabs", x: b, y: first + (behind[0]!.h - 82) / 2, w: 268, h: 82 };
  }
  const pcW = PC_WIDTH[sizeOf(layout, PC)];
  const pc: Node = { id: PC, key: PC, kind: "pc", name: "This PC", x: pcX, y: 0, w: pcW, h: Math.round((pcW - 32) * 0.625) + 118 };
  const rest: Node[] = placed.map((p, i) => ({ id: `idle-${p.key}`, key: p.key, kind: "idle" as const, name: p.name,
    x: pcX + (i % 2) * (WIDTH.m + GAP), y: pc.h + 24 + Math.floor(i / 2) * 156, w: WIDTH[sizeOf(layout, p.key)], h: cardHeight(layout, p.key) }));
  nodes.push(pc, ...(tabs ? [tabs] : []), ...using, ...asking, ...paused, ...line, ...behind, ...rest);

  if (custom) {
    // An agent's first card sits where the user put it; its other cards, and new agents, go to the nearest free spot below.
    const fixed: Node[] = [], loose: Node[] = [];
    const seen = new Set<string>();
    for (const n of nodes) {
      const at = layout.pos[n.key];
      if (at) { n.x = at.x; n.y = at.y; }
      if (at && !seen.has(n.key)) fixed.push(n); else loose.push(n);
      seen.add(n.key);
    }
    for (const n of loose) {
      for (let hit: Node | undefined; (hit = fixed.find((o) => overlap(n, o)));) n.y = hit.y + full(hit) + GAP;
      fixed.push(n);
    }
  }

  const links: Link[] = [];
  const join = (from: Node, to: Node, kind: Link["kind"], at = 0.5) => links.push({ id: `${from.id}-${to.id}`, kind, ...curve(from, to, at) });
  for (const n of using) join(n, pc, n.task!.moving ? "flow" : "wait", 0.37);
  line.forEach((n, i) => (i ? join(n, line[i - 1]!, "wait") : join(n, pc, "wait", 0.65)));
  if (tabs) for (const n of behind) join(n, tabs, n.task!.moving ? "flow" : "wait");

  const groups = layout.groups.flatMap((g) => {
    const members = nodes.filter((n) => layout.looks[n.key]?.group === g.id);
    if (!members.length || !(custom || customizing)) return [];
    const box = bounds(members);
    return [{ ...g, x: box.x - 16, y: box.y - 48, w: box.w + 32, h: box.h + 64 }];
  });
  const plain = !custom && !customizing;
  return { nodes, links, heads: plain ? heads : [], groups, box: bounds([...nodes, ...groups]),
    free: idle.filter((f) => !placed.includes(f)) };
}

const overlap = (p: Node, q: Node) => p.x < q.x + q.w && q.x < p.x + p.w && p.y < q.y + full(q) && q.y < p.y + full(p);

function bounds(list: (Box & { task?: Work })[]): Box {
  const x = Math.min(...list.map((n) => n.x)), y = Math.min(...list.map((n) => n.y));
  return { x, y, w: Math.max(...list.map((n) => n.x + n.w)) - x, h: Math.max(...list.map((n) => n.y + full(n))) - y };
}

/** A line between the two sides that face each other. ``at``: how far down (or along) the target it lands. */
function curve(f: Box, t: Box, at: number): { d: string; from: Point; to: Point } {
  const side = t.x >= f.x + f.w ? "right" : t.y >= f.y + f.h ? "down" : f.y >= t.y + t.h ? "up" : f.x >= t.x + t.w ? "left" : "right";
  const flat = side === "right" || side === "left";
  const from = flat ? { x: side === "right" ? f.x + f.w : f.x, y: f.y + f.h / 2 } : { x: f.x + f.w / 2, y: side === "down" ? f.y + f.h : f.y };
  const to = flat ? { x: side === "right" ? t.x : t.x + t.w, y: t.y + t.h * at }
    : { x: Math.min(Math.max(from.x, t.x + 24), t.x + t.w - 24), y: side === "down" ? t.y : t.y + t.h };
  const bend = Math.max(24, (flat ? Math.abs(to.x - from.x) : Math.abs(to.y - from.y)) / 2) * (side === "right" || side === "down" ? 1 : -1);
  const [p, q] = flat ? [{ x: from.x + bend, y: from.y }, { x: to.x - bend, y: to.y }] : [{ x: from.x, y: from.y + bend }, { x: to.x, y: to.y - bend }];
  return { from, to, d: `M ${from.x} ${from.y} C ${p.x} ${p.y} ${q.x} ${q.y} ${to.x} ${to.y}` };
}

/** The size whose width is closest, for dragging a corner. */
export function nearestSize(key: string, width: number): Size {
  const widths = key === PC ? PC_WIDTH : WIDTH;
  return (["s", "m", "l"] as const).reduce((best, s) => (Math.abs(widths[s] - width) < Math.abs(widths[best] - width) ? s : best), "m");
}
