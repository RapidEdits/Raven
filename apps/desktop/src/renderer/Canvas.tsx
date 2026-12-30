import { useEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent as Press } from "react";
import type { Agent, Finished, Overview } from "./global";
import { Actions, detailOf, Dot, stepsText, ThisPC, type Run } from "./cards";
import { arrange, COLORS, colorOf, EMPTY, hasActions, keyOf, linesOf, loadLayout, nearestSize, PC, saveLayout, showOf, sizeOf, TABS,
  type Layout, type Link, type Look, type Node, type Point, type Show } from "./layout";
import { firstLine } from "./work";

interface Props {
  overview: Overview;
  finished: Finished[];
  customizing: boolean;
  busy: boolean;
  locked: boolean;
  run: Run;
  onDone: () => void;
  onDetails: (taskId: string) => void;
  onOpen: (chatId: string) => void;
  onGive: (agentId: string | null) => void;
  onEdit: (agent: Agent) => void;
}
interface View { k: number; x: number; y: number }

const GRID = 8;
const snap = (n: number) => Math.round(n / GRID) * GRID;
const SHOWN: [keyof Show, string][] = [["now", "What it is doing now"], ["task", "Its task"], ["steps", "Steps and misses"], ["last", "Last result"]];
const SIZES = [["s", "Small"], ["m", "Medium"], ["l", "Large"]] as const;

export function Canvas(p: Props) {
  const { overview, customizing } = p;
  const { tasks, agents } = overview;
  const [layout, setLayout] = useState(loadLayout);
  const [undo, setUndo] = useState<Layout[]>([]);
  const [selected, setSelected] = useState<string | null>(null); // an agent, "pc", or "group:<id>"
  const [view, setView] = useState<View | null>(null); // null: fitted to the window
  const [area, setArea] = useState({ w: 0, h: 0 });
  const box = useRef<HTMLDivElement>(null);
  const latest = useRef(layout);
  latest.current = layout;
  const scene = useMemo(() => arrange(tasks, agents, layout, customizing), [tasks, agents, layout, customizing]);

  useEffect(() => {
    const watch = new ResizeObserver(([e]) => { if (e) setArea({ w: e.contentRect.width, h: e.contentRect.height }); });
    if (box.current) watch.observe(box.current);
    return () => watch.disconnect();
  }, []);
  useEffect(() => { if (!customizing) { setSelected(null); setUndo([]); } }, [customizing]);

  const fit = useMemo<View>(() => {
    const k = Math.min(1, Math.max(0.7, Math.min((area.w - 24) / scene.box.w, (area.h - 24) / scene.box.h)));
    const x = Math.max(12, (area.w - scene.box.w * k) / 2);
    return { k, x: x - scene.box.x * k, y: 12 - scene.box.y * k };
  }, [area, scene.box.x, scene.box.y, scene.box.w, scene.box.h]);
  // While arranging, the view holds still, or a dragged card would slide away from the pointer.
  const held = useRef<{ area: typeof area; view: View } | null>(null);
  if (!customizing) held.current = null;
  else if (held.current?.area !== area) held.current = { area, view: fit };
  const at = view ?? held.current?.view ?? fit;
  const now = useRef(at);
  now.current = at;

  function zoom(factor: number, x = area.w / 2, y = area.h / 2) {
    const v = now.current;
    const k = Math.min(2, Math.max(0.3, v.k * factor));
    setView({ k, x: x - (x - v.x) * (k / v.k), y: y - (y - v.y) * (k / v.k) });
  }
  const zoomRef = useRef(zoom);
  zoomRef.current = zoom;
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => { // React's own wheel listener cannot stop the page from zooming
      e.preventDefault();
      const r = el.getBoundingClientRect();
      if (e.ctrlKey) zoomRef.current(Math.exp(-e.deltaY / 400), e.clientX - r.left, e.clientY - r.top);
      else setView({ ...now.current, x: now.current.x - (e.shiftKey ? e.deltaY : e.deltaX), y: now.current.y - (e.shiftKey ? 0 : e.deltaY) });
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, []);

  /** Follow the pointer until it is released; ``move`` gets the distance on the canvas since the press. */
  function drag(e: Press, move: (d: Point) => void, end?: () => void) {
    if (e.button !== 0) return;
    e.stopPropagation();
    const start = { x: e.clientX, y: e.clientY };
    const go = (m: PointerEvent) => move({ x: m.clientX - start.x, y: m.clientY - start.y });
    const stop = () => {
      window.removeEventListener("pointermove", go);
      window.removeEventListener("pointerup", stop);
      window.removeEventListener("pointercancel", stop);
      end?.();
    };
    window.addEventListener("pointermove", go);
    window.addEventListener("pointerup", stop);
    window.addEventListener("pointercancel", stop);
  }

  function change(next: Layout, remember: Layout | null = latest.current) {
    if (remember) setUndo((u) => [...u.slice(-49), remember]);
    latest.current = next;
    setLayout(next);
    saveLayout(next);
  }
  const look = (key: string, part: Partial<Look>) => change({ ...layout, looks: { ...layout.looks, [key]: { ...layout.looks[key], ...part } } });

  /** Every card keeps its place from the first move on, so arranging one never shuffles the others. */
  function pinned(): Layout {
    const pos = { ...latest.current.pos };
    for (const n of scene.nodes) pos[n.key] ??= { x: n.x, y: n.y };
    return { ...latest.current, pos };
  }
  function moveBy(base: Layout, keys: string[], d: Point): Layout {
    const pos = { ...base.pos };
    for (const key of keys) { const from = base.pos[key]; if (from) pos[key] = { x: snap(from.x + d.x), y: snap(from.y + d.y) }; }
    return { ...base, pos };
  }
  function dragCards(e: Press, keys: string[], pick: string | null) {
    if (!customizing) return;
    setSelected(pick);
    const before = latest.current, base = pinned();
    let moved = false;
    drag(e, (d) => {
      if (!moved && Math.hypot(d.x, d.y) < 4) return;
      change(moveBy(base, keys, { x: d.x / now.current.k, y: d.y / now.current.k }), moved ? null : before);
      moved = true;
    });
  }
  function resize(e: Press, n: Node, side: 1 | -1) {
    const before = latest.current;
    drag(e, (d) => {
      const size = nearestSize(n.key, n.w + (side * d.x) / now.current.k);
      const cur = latest.current;
      if (sizeOf(cur, n.key) === size) return;
      change({ ...cur, looks: { ...cur.looks, [n.key]: { ...cur.looks[n.key], size } } }, cur === before ? before : null);
    });
  }
  function nudge(e: KeyboardEvent, key: string) {
    const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (!customizing || !step) return;
    e.preventDefault();
    change(moveBy(pinned(), [key], { x: step[0]! * GRID, y: step[1]! * GRID }));
  }
  function pan(e: Press) {
    if (customizing) setSelected(null);
    const from = now.current;
    drag(e, (d) => { if (Math.hypot(d.x, d.y) >= 3) setView({ ...from, x: from.x + d.x, y: from.y + d.y }); });
  }
  /** Tabbing to a card that is out of view brings it in. */
  function reveal(n: Node) {
    const v = now.current;
    const x = v.x + n.x * v.k, y = v.y + n.y * v.k, w = n.w * v.k, h = n.h * v.k;
    const dx = x < 0 ? 12 - x : x + w > area.w ? Math.max(12 - x, area.w - 12 - x - w) : 0;
    const dy = y < 0 ? 12 - y : y + h > area.h ? Math.max(12 - y, area.h - 12 - y - h) : 0;
    if (dx || dy) setView({ ...v, x: v.x + dx, y: v.y + dy });
  }

  function addGroup() {
    const id = `g${Date.now().toString(36)}`;
    const member = selected && !selected.startsWith("group:") && selected !== PC ? selected : null;
    change({ ...layout, groups: [...layout.groups, { id, name: `Group ${layout.groups.length + 1}`, color: COLORS[layout.groups.length % COLORS.length]![0] }],
      looks: member ? { ...layout.looks, [member]: { ...layout.looks[member], group: id } } : layout.looks });
    setSelected(`group:${id}`);
  }

  const color = (key: string) => colorOf(layout, agents, key);
  const names = [...agents.map((a) => ({ key: a.id, name: a.name })), { key: keyOf(null), name: "Any agent" }];

  const card = (n: Node) => {
    const show = showOf(layout, n.key);
    const last = show.last ? p.finished.find((f) => keyOf(f.agent_id) === n.key) : undefined;
    const t = n.task;
    const body = <>
      <span className="card-name"><Dot color={color(n.key)} /><strong>{n.name}</strong></span>
      {show.task && <span className="card-task" style={{ WebkitLineClamp: linesOf(layout, n.key), minHeight: 21 * linesOf(layout, n.key) }}>
        {t?.goal ?? "Nothing to do right now"}</span>}
      {show.now && <span className={`detail ${t?.state ?? "free"}`}>{t ? detailOf(t, tasks) : "Free"}</span>}
      {show.steps && <span className="card-more">{t ? stepsText(t.steps, t.missed) : "No steps yet"}</span>}
      {show.last && <span className="card-more">{last ? `Last: ${firstLine(last.text) || last.goal}` : "No results yet"}</span>}
    </>;
    return <button type="button" className={`card ${t?.state ?? "free"}`} title={t?.goal} data-task-id={t?.id} style={{ height: n.h }}
      onClick={() => { if (customizing) setSelected(n.key); else if (t) p.onDetails(t.id); else p.onGive(n.key === keyOf(null) ? null : n.key); }}
      onKeyDown={(e) => nudge(e, n.key)} disabled={!customizing && !t && p.locked}>{body}</button>;
  };

  return <div className={customizing ? "canvas-area customizing" : "canvas-area"}>
    <div className="canvas-main">
      {customizing && <div className="canvas-tools"><strong>Drag cards to arrange them</strong>
        <span className="actions"><button type="button" onClick={addGroup}>Add a group</button>
          <button type="button" disabled={!undo.length} onClick={() => { const back = undo.at(-1); if (back) { setUndo(undo.slice(0, -1)); change(back, null); } }}>Undo</button></span></div>}
      <div className="canvas" ref={box} onPointerDown={pan} data-testid="canvas"
        style={{ "--grid": `${24 * at.k}px`, backgroundPosition: `${at.x}px ${at.y}px` } as CSSProperties}>
        <div className="world" style={{ transform: `translate(${at.x}px, ${at.y}px) scale(${at.k})` }}>
          {scene.groups.map((g) => <div key={g.id} className={selected === `group:${g.id}` ? "group selected" : "group"}
            style={{ left: g.x, top: g.y, width: g.w, height: g.h, borderColor: g.color, color: g.color }}
            onPointerDown={(e) => dragCards(e, Object.keys(layout.looks).filter((k) => layout.looks[k]?.group === g.id), `group:${g.id}`)}>
            <strong>{g.name}</strong></div>)}
          {scene.heads.map((h) => <h2 key={h.text} style={{ left: h.x, top: h.y }}>{h.text}</h2>)}
          {scene.nodes.map((n) => <div key={n.id} className={`node${customizing && selected === n.key ? " selected" : ""}`} style={{ left: n.x, top: n.y, width: n.w }}
            onPointerDown={customizing ? (e) => dragCards(e, [n.key], n.key === TABS ? null : n.key) : n.kind === "tabs" ? undefined : (e) => e.stopPropagation()}
            onFocus={(e) => { if ((e.target as HTMLElement).matches(":focus-visible")) reveal(n); }}>
            {n.kind === "pc" ? <div className="pc-size" style={{ height: n.h }}><ThisPC user={tasks.find((t) => t.state === "using_pc")} busy={p.busy || customizing} run={p.run} onOpen={p.onOpen} /></div>
              : n.kind === "tabs" ? <div className="card tabs-node" style={{ height: n.h }}><strong>Its own Chrome tabs</strong><span className="muted">Away from your work</span></div>
              : card(n)}
            {hasActions(n.task) && !customizing && <Actions task={n.task!} busy={p.busy} run={p.run} onOpen={p.onOpen} />}
            {customizing && selected === n.key && ([["nw", -1], ["ne", 1], ["sw", -1], ["se", 1]] as const).map(([corner, side]) =>
              <i key={corner} className={`handle ${corner}`} onPointerDown={(e) => resize(e, n, side)} />)}
          </div>)}
          <Links links={scene.links} />
        </div>
      </div>
      <div className="canvas-foot">
        {!customizing && <div className="free-agents">{scene.free.length > 0 && <strong>Free</strong>}
          {scene.free.map((f) => <button key={f.key} type="button" disabled={p.locked} onClick={() => p.onGive(f.key === keyOf(null) ? null : f.key)}>
            <Dot color={color(f.key)} />{f.name}<span>Give a task</span></button>)}</div>}
        <div className="zoom" role="group" aria-label="Zoom">
          <button type="button" aria-label="Zoom out" onClick={() => zoom(1 / 1.2)}>−</button><span>{Math.round(at.k * 100)}%</span>
          <button type="button" aria-label="Zoom in" onClick={() => zoom(1.2)}>+</button>
          <button type="button" onClick={() => { held.current = null; setView(customizing ? fit : null); }}>Fit</button></div>
      </div>
    </div>
    {customizing && panel()}
  </div>;

  function panel() {
    const group = layout.groups.find((g) => `group:${g.id}` === selected);
    const agent = agents.find((a) => a.id === selected);
    const isCard = selected !== null && !group && selected !== PC;
    const title = group ? "Group" : selected === PC ? "This PC" : isCard ? names.find((n) => n.key === selected)?.name ?? "Deleted agent" : "Customize";
    const hidden = names.filter((n) => layout.looks[n.key]?.hidden);
    const swatches = (value: string, pick: (c: string) => void) => <div className="swatches">{COLORS.map(([c, name]) =>
      <button key={c} type="button" aria-label={name} aria-pressed={value === c} style={{ background: c }} onClick={() => pick(c)} />)}</div>;
    const setGroup = (part: { name?: string; color?: string }) => change({ ...layout, groups: layout.groups.map((g) => (g === group ? { ...g, ...part } : g)) });
    return <aside className="customize" aria-label="Customize">
      <h2 className="big">{title}</h2>
      {group && <>
        <label className="field">Name<input value={group.name} maxLength={30} onChange={(e) => setGroup({ name: e.target.value })} /></label>
        <h2>Color</h2>{swatches(group.color, (c) => setGroup({ color: c }))}
        <h2>Who is in it</h2>
        {names.map((n) => <label key={n.key} className="toggle"><span>{n.name}</span><input type="checkbox" role="switch"
          checked={layout.looks[n.key]?.group === group.id} onChange={(e) => look(n.key, { group: e.target.checked ? group.id : undefined })} /></label>)}
        <span className="actions"><button type="button" className="danger" onClick={() => { change({ ...layout, groups: layout.groups.filter((g) => g !== group),
          looks: Object.fromEntries(Object.entries(layout.looks).map(([k, v]) => [k, v.group === group.id ? { ...v, group: undefined } : v])) }); setSelected(null); }}>Remove group</button></span>
      </>}
      {isCard && <><h2>Color</h2>{swatches(color(selected), (c) => look(selected, { color: c }))}</>}
      {(isCard || selected === PC) && <><h2>Size</h2><div className="segments">{SIZES.map(([size, name]) =>
        <label key={size}><input type="radio" name="card-size" checked={sizeOf(layout, selected!) === size} onChange={() => look(selected!, { size })} />{name}</label>)}</div></>}
      {isCard && <>
        <h2>Show on the card</h2>
        {SHOWN.map(([key, name]) => <label key={key} className="toggle"><span>{name}</span><input type="checkbox" role="switch" checked={showOf(layout, selected)[key]}
          onChange={(e) => look(selected, { show: { ...layout.looks[selected]?.show, [key]: e.target.checked } })} /></label>)}
        {layout.groups.length > 0 && <label className="field">Group<select value={layout.looks[selected]?.group ?? ""}
          onChange={(e) => look(selected, { group: e.target.value || undefined })}><option value="">None</option>
          {layout.groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}</select></label>}
        <span className="actions">{agent && <button type="button" onClick={() => p.onEdit(agent)}>Edit agent</button>}
          <button type="button" onClick={() => { look(selected, { hidden: true }); setSelected(null); }}>Hide from canvas</button></span>
      </>}
      {!selected && <>
        <p className="muted">Choose a card to change its color, size and what it shows. Arrow keys move it too.</p>
        {layout.groups.filter((g) => !scene.groups.some((s) => s.id === g.id)).map((g) => <button key={g.id} type="button" onClick={() => setSelected(`group:${g.id}`)}>{g.name}, empty</button>)}
        {hidden.length > 0 && <><h2>Hidden</h2>{hidden.map((n) => <div key={n.key} className="hidden-agent"><span>{n.name}</span>
          <button type="button" onClick={() => look(n.key, { hidden: false })}>Show</button></div>)}
          <p className="muted">A hidden agent still appears when it needs you.</p></>}
      </>}
      <span className="actions customize-end"><button type="button" className="primary" onClick={p.onDone}>Done</button>
        <button type="button" onClick={() => { change(EMPTY); setSelected(null); held.current = null; setView(null); }}>Reset layout</button></span>
    </aside>;
  }
}

/** Orange with moving dots: work is passing now. Thin and still: connected, waiting its turn. */
function Links({ links }: { links: Link[] }) {
  return <>
    <svg className="links" aria-hidden="true">{links.map((l) => <g key={l.id} className={l.kind}>
      {l.kind === "flow" && <path className="glow" d={l.d} />}
      <path className="wire" d={l.d} />
      <circle className="port" cx={l.from.x} cy={l.from.y} r="5" />
      {l.kind === "flow" && <circle className="halo" cx={l.to.x} cy={l.to.y} r="11" />}
      <circle className="port in" cx={l.to.x} cy={l.to.y} r="5" />
    </g>)}</svg>
    {links.filter((l) => l.kind === "flow").flatMap((l) => [0, 1, 2].map((i) =>
      <i key={`${l.id}-${i}`} className="moving-dot" style={{ offsetPath: `path("${l.d}")`, animationDelay: `${-i}s` }} />))}
  </>;
}
