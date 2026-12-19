import { useCallback, useEffect, useState } from "react";
import type { ErrorBody } from "../../../../packages/contracts/src/index";
import type { DocumentDetail, DocumentSummary, PreviewCell } from "./global";

/**
 * Generated files for the open chat, with previews and saved versions.
 */
export function DocumentsPanel({ chatId, refreshKey, focusId }: { chatId: string; refreshKey: number; focusId: string | null }) {
  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [version, setVersion] = useState<number | undefined>(undefined);
  const [detail, setDetail] = useState<DocumentDetail | null>(null);
  const [error, setError] = useState<ErrorBody | null>(null);

  const load = useCallback(async () => {
    const r = await window.raven.listDocuments(chatId);
    if (!r.ok) return setError(r.error);
    setDocs(r.data);
    setSelected((cur) => (focusId && r.data.some((d) => d.id === focusId) ? focusId : cur && r.data.some((d) => d.id === cur) ? cur : r.data[0]?.id ?? null));
    setVersion(undefined);
  }, [chatId, focusId]);

  useEffect(() => { void load(); }, [load, refreshKey]);

  useEffect(() => {
    if (!selected) return setDetail(null);
    void (async () => {
      const r = await window.raven.getDocument(selected, version);
      if (r.ok) { setDetail(r.data); setError(null); } else setError(r.error);
    })();
  }, [selected, version, refreshKey]);

  async function open(how: "app" | "folder" | "render") {
    if (!detail) return;
    const r = await window.raven.openDocument(detail.id, detail.version, how);
    setError(r.ok ? null : r.error);
  }

  if (docs.length === 0) return null;

  return (
    <aside className="docs" aria-label="Documents" data-testid="documents">
      <h2>{docs.some((d) => d.format === "aep" || d.format === "mp4") ? "Artifacts" : "Documents"}</h2>
      <ul className="doc-list">
        {docs.map((d) => (
          <li key={d.id}>
            <button className={d.id === selected ? "doc-item active" : "doc-item"} aria-current={d.id === selected ? "true" : undefined}
              onClick={() => { setSelected(d.id); setVersion(undefined); }}>
              <span>{d.title}</span>
              <span className="muted">{appName(d.format)} · v{d.version}</span>
            </button>
          </li>
        ))}
      </ul>

      {detail && (
        <div className="doc-detail">
          <div className="doc-actions">
            <label className="muted" htmlFor="doc-version">Version</label>
            <select id="doc-version" value={detail.version} onChange={(e) => setVersion(Number(e.target.value))}>
              {detail.versions.map((v) => (
                <option key={v.version} value={v.version}>v{v.version}: {v.change_summary.slice(0, 60)}</option>
              ))}
            </select>
            <button className="primary" onClick={() => void open("app")} disabled={!detail.file_ok}
              data-testid={`open-${detail.format ?? "docx"}`}>
              {detail.format === "mp4" ? "Play video" : `Open in ${appName(detail.format)}`}
            </button>
            {detail.render_ok !== undefined && (
              <button className="ghost" onClick={() => void open("render")} disabled={!detail.render_ok} data-testid="open-mp4">
                Play video
              </button>
            )}
            <button className="ghost" onClick={() => void open("folder")} disabled={!detail.file_ok}>Show in folder</button>
          </div>
          {!detail.file_ok && <p className="error">The saved file is missing or was changed outside Raven.</p>}
          {detail.render_ok === false && <p className="error">The rendered video is missing or was changed outside Raven.</p>}
          {detail.version !== detail.current_version && <p className="muted">Viewing an older version (originals are kept).</p>}
          {detail.preview.summary && <p className="doc-summary">{detail.preview.summary}</p>}
          {detail.preview.notes && (detail.format === "mp4" || detail.format === "aep") &&
            <p className="doc-summary" style={{ whiteSpace: "pre-line" }}>{detail.preview.notes}</p>}
          {detail.preview.tables.map((t) => (
            <div key={t.id} className="doc-table-wrap">
              {t.title && <h3>{t.title}</h3>}
              <table className="doc-table">
                <thead><tr>{t.columns.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
                <tbody>
                  {t.rows.map((r) => (
                    <tr key={r.row_id}>{r.cells.map((c, i) => <Cell key={i} cell={c} />)}</tr>
                  ))}
                  {t.totals && (
                    <tr className="totals">{t.totals.map((v, i) => <td key={i}>{i === 0 && !v ? "Total" : v}</td>)}</tr>
                  )}
                </tbody>
              </table>
            </div>
          ))}
          {detail.preview.sources.length > 0 && (
            <ol className="doc-sources">
              {detail.preview.sources.map((s) => <li key={s}>{s}</li>)}
            </ol>
          )}
        </div>
      )}
      {error && <p className="error" role="alert">{error.message}</p>}
    </aside>
  );
}

function appName(format: DocumentSummary["format"]) {
  return { aep: "After Effects", xlsx: "Excel", docx: "Word", mp4: "Video" }[format ?? "docx"];
}

function Cell({ cell }: { cell: PreviewCell }) {
  return (
    <td className={`cell-${cell.status}`}>
      {cell.text}
      {cell.source !== null && <sup className="muted"> [{cell.source}]</sup>}
      {cell.user && <sup className="muted"> [user]</sup>}
    </td>
  );
}
