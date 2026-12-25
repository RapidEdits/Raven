import { useState } from "react";
import type { Chat } from "./global";
import { Icon } from "./Icons";

export function when(iso: string): string {
  const d = new Date(iso);
  const days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 86_400_000);
  if (days <= 0) return d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  if (days === 1) return "yesterday";
  if (days < 7) return d.toLocaleDateString([], { weekday: "long" });
  return d.toLocaleDateString([], { day: "numeric", month: "short", ...(d.getFullYear() === new Date().getFullYear() ? {} : { year: "numeric" }) });
}

function state(chat: Chat): { text: string; tone: string } {
  const at = when(chat.updated_at);
  switch (chat.status) {
    case "running": case "queued": case "recovering": return { text: "Working", tone: "ok" };
    case "waiting_for_user": return { text: "Needs you", tone: "accent" };
    case "paused": return { text: chat.status_reason ? `Paused, ${chat.status_reason}` : "Paused", tone: "accent" };
    case "failed": return { text: `Didn't finish, ${at}`, tone: "bad" };
    case "cancelled": return { text: `Stopped ${at}`, tone: "" };
    case "completed": return { text: `Finished ${at}`, tone: "" };
    default: return { text: at, tone: "" };
  }
}

/** Chats that were opened but never used are not worth a row. */
export const used = (chat: Chat) => !!chat.status || chat.title !== "New chat";

export function ChatRows({ chats, onOpen, disabled }: { chats: Chat[]; onOpen: (id: string) => void; disabled: boolean }) {
  return <ul className="rows">{chats.map((c) => {
    const s = state(c);
    return <li key={c.id}><button type="button" className="chat-row" data-chat-id={c.id} disabled={disabled} title={c.title} onClick={() => onOpen(c.id)}>
      <span className="who">{c.agent_name ?? "Any agent"}</span><span className="what">{c.title}</span><span className={`state ${s.tone}`}>{s.text}</span>
    </button></li>;
  })}</ul>;
}

export function History({ chats, onOpen, disabled }: { chats: Chat[]; onOpen: (id: string) => void; disabled: boolean }) {
  const [filter, setFilter] = useState("");
  const wanted = filter.trim().toLowerCase();
  const found = chats.filter((c) => used(c) && (!wanted || `${c.title} ${c.agent_name ?? "Any agent"}`.toLowerCase().includes(wanted)));
  return <div className="page history">
    <div className="page-head"><h1>History</h1>
      <label className="search"><Icon name="search" size={15} /><span className="sr-only">Search history</span>
        <input type="search" value={filter} placeholder="Search" onChange={(e) => setFilter(e.target.value)} /></label></div>
    {found.length ? <ChatRows chats={found} onOpen={onOpen} disabled={disabled} />
      : <p className="muted">{wanted ? "Nothing matches that." : "Tasks you give Raven are listed here."}</p>}
  </div>;
}
