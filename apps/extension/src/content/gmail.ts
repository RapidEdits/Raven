import type { Registry } from "./registry.ts";

/** Gmail reader (spec §3.2). All selectors live in SEL so a Gmail redesign is a one-file fix. Output is untrusted email content. */
const SEL = {
  row: "tr.zA", unread: "zE", sender: "span[email]", subject: ".bog", snippet: ".y2",
  date: "td.xW span[title], td.xW span", attach: ".aKS, img[alt='Attachment']",
  threadSubject: "h2.hP", message: "div.adn", msgSender: "span.gD[email], span[email]", msgTo: "span.g2[email]", msgDate: "span.g3[title], span.g3", body: "div.a3s",
};
const CAP_MSG = 8192, CAP_TOTAL = 30_000, CAP_ROWS = 50;
const txt = (el: Element | null | undefined) => (el?.textContent ?? "").replace(/\s+/g, " ").trim();

/**
 * Give a list row a clickable id valid for the CURRENT snapshot. Reuse only an entry that opens the thread: the row
 * itself, else a link inside it. Never a checkbox, star or other toggle. Otherwise register the row.
 */
function rowElementId(reg: Registry, row: Element, subject: string): string {
  let link: string | null = null;
  for (const [id, e] of reg.entries) {
    const el = e.ref.deref();
    if (!el || !e.record.actions.includes("click") || e.sensitive) continue;
    if (el === row && e.liveFingerprint) return id;
    if (!link && row.contains(el) && e.record.role === "link") link = id;
  }
  if (link) return link;
  const id = reg.idFor(row);
  const r = row.getBoundingClientRect();
  const record = { id, parent: null, role: "button", label: subject, visible: r.width > 0 && r.height > 0, enabled: true, actions: ["click"] } as never;
  reg.entries.set(id, { ref: new WeakRef(row), fingerprint: `${row.localName}|button|${subject}`, record, sensitive: false,
                        liveFingerprint: (el) => `${el.localName}|button|${txt(el.querySelector(SEL.subject))}` });
  return id;
}

export function gmailRead(doc: Document = document, reg?: Registry): unknown {
  const msgs = Array.from(doc.querySelectorAll(SEL.message));
  if (msgs.length) {
    let total = 0, anyTrunc = false;
    const messages = msgs.map((m) => {
      const s = m.querySelector(SEL.msgSender);
      let body = (m.querySelector(SEL.body) as HTMLElement | null)?.innerText?.trim() ?? txt(m.querySelector(SEL.body));
      const room = Math.max(0, Math.min(CAP_MSG, CAP_TOTAL - total));
      const truncated = body.length > room; if (truncated) { body = body.slice(0, room); anyTrunc = true; }
      total += body.length;
      const d = m.querySelector(SEL.msgDate);
      const to = Array.from(m.querySelectorAll(SEL.msgTo)).map((t) => ({ name: t.getAttribute("name") || txt(t), email: t.getAttribute("email") || "" }));
      return { to, sender: s?.getAttribute("name") || txt(s), sender_email: s?.getAttribute("email") || undefined,
               date: d?.getAttribute("title") || txt(d), body, truncated };
    });
    return { mode: "thread", subject: txt(doc.querySelector(SEL.threadSubject)), messages, truncated: anyTrunc };
  }
  const rows = Array.from(doc.querySelectorAll(SEL.row));
  if (!rows.length) return { error: { code: "unsupported_layout", message: "No Gmail list or thread found on this page." } };
  reg?.watch(doc); // act() verifies clicks by counting DOM mutations
  if (reg && !reg.snapshotId) reg.snapshotId = reg.newSnapshotId();
  return {
    mode: "list", snapshot_id: reg?.snapshotId, truncated: rows.length > CAP_ROWS,
    rows: rows.slice(0, CAP_ROWS).map((r, i) => {
      const s = r.querySelector(SEL.sender); const d = r.querySelector(SEL.date);
      const subject = txt(r.querySelector(SEL.subject));
      return { row_id: `r${i + 1}`, element_id: reg ? rowElementId(reg, r, subject) : undefined, sender: s?.getAttribute("name") || txt(s), sender_email: s?.getAttribute("email") || undefined,
               subject, snippet: txt(r.querySelector(SEL.snippet)).replace(/^-\s*/, ""),
               date: d?.getAttribute("title") || txt(d), unread: r.classList.contains(SEL.unread), attachment: !!r.querySelector(SEL.attach) };
    }),
  };
}
