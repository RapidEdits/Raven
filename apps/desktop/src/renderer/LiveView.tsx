import { useEffect, useState } from "react";
import { frameUrl } from "./work";

/** The screen as Raven sees it, private windows already black: live while it works, then the last frame it saw. */
export function LiveView({ taskId, live, waiting, onFrame }: { taskId: string; live: boolean; waiting: boolean; onFrame: (has: boolean) => void }) {
  const [view, setView] = useState<{ frame: string; note: string; live: boolean } | null>(null);

  useEffect(() => {
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      if (live) {
        const r = await window.raven.liveScreen().catch(() => null);
        if (disposed) return;
        if (r?.ok && r.data.frame && r.data.task_id === taskId) {
          const s = r.data.looked_s;
          setView({ frame: r.data.frame, live: true, note: s === null ? "Live, waiting for its first look"
            : s < 1.5 ? "Live, looking now" : `Live, last looked ${Math.round(s)} s ago` });
        } else setView((v) => (v?.live ? { ...v, live: false, note: "Not looking right now" } : v));
        timer = setTimeout(() => void poll(), 250);
      } else {
        const r = await window.raven.lastScreen().catch(() => null);
        if (disposed) return;
        if (r?.ok && r.data?.task_id === taskId) {
          const at = new Date(r.data.at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
          setView({ frame: r.data.frame, live: false, note: `${waiting ? "Waiting for you, last frame" : "Last frame"} ${at}` });
        } else {
          setView(null);
          timer = setTimeout(() => void poll(), 1000); // the frame is saved a moment after the task stops
        }
      }
    }
    void poll();
    return () => { disposed = true; clearTimeout(timer); };
  }, [taskId, live, waiting]);

  const has = !!view;
  useEffect(() => { onFrame(has); return () => onFrame(false); }, [has, onFrame]);

  if (!view) return null;
  return (
    <figure className="live-view" data-testid="live-view">
      <img src={frameUrl(view.frame)} alt="Your screen as Raven sees it" />
      <figcaption><span className={view.live ? "live-dot on" : "live-dot"} /><strong>{view.note}</strong>
        <span>Password managers, terminals and security windows stay black</span></figcaption>
    </figure>
  );
}
