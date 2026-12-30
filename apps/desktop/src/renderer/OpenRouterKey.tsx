import { useEffect, useState, type FormEvent } from "react";
import type { OpenRouterInfo, ServiceStatus } from "./global";

/** D089/D097: OpenRouter's free models: they drive PC tasks by sight, and take over when the user's own model is at its limit. */
export function OpenRouterKey({ status, onChanged }: { status: ServiceStatus; onChanged: () => void }) {
  const saved = !!status.openrouter?.configured;
  const [info, setInfo] = useState<OpenRouterInfo | null>(null);
  const [editing, setEditing] = useState(false);
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function look() {
    const result = await window.raven.openrouter("get");
    if (result.ok) {
      setInfo(result.data);
      setError(null);
    } else setError(result.error.message);
  }

  useEffect(() => {
    if (saved) void look();
    else setInfo(null);
  }, [saved]);

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const result = await window.raven.openrouter("set", key.trim());
    setBusy(false);
    if (!result.ok) return setError(result.error.message);
    setKey("");
    setEditing(false);
    onChanged();
    void look();
  }

  async function remove() {
    setBusy(true);
    const result = await window.raven.openrouter("remove");
    setBusy(false);
    if (!result.ok) return setError(result.error.message);
    onChanged();
  }

  if (status.simulated) return null;

  if (editing) {
    return (
      <form className="model-key" onSubmit={save} aria-label="OpenRouter key">
        <label htmlFor="openrouter-key">OpenRouter API key</label>
        <input id="openrouter-key" data-testid="openrouter-key" type="password" autoComplete="off" spellCheck={false}
          placeholder="sk-or-…" value={key} onChange={(e) => setKey(e.target.value)} disabled={busy} autoFocus />
        <div className="model-key-sub">Checked with OpenRouter, then kept in Windows Credential Manager. Free models that see the screen
          drive PC tasks. Your requests and shared screen go to the companies that run them: some keep them for up to 55 days, and NVIDIA uses them to train its models.</div>
        {error && <div className="model-key-error" role="alert">{error}</div>}
        <div className="model-key-actions">
          <button type="submit" className="primary" disabled={busy || key.trim().length < 20} data-testid="openrouter-save">
            {busy ? "Checking…" : "Save"}</button>
          <button type="button" className="ghost" onClick={() => { setEditing(false); setError(null); setKey(""); }} disabled={busy}>Cancel</button>
        </div>
      </form>
    );
  }

  if (!saved) {
    return (
      <section className="model-key" aria-label="OpenRouter">
        <div className="model-key-sub">Add free models from OpenRouter. The ones that see the screen drive PC tasks; free text models help when your own model is at its limit.</div>
        <button type="button" onClick={() => setEditing(true)} data-testid="openrouter-add">Use my OpenRouter key</button>
      </section>
    );
  }

  return (
    <section className="model-key" aria-label="OpenRouter">
      <div className="model-key-line"><strong>OpenRouter free models</strong></div>
      {info?.rejected && <div className="model-key-error" role="alert">OpenRouter no longer accepts this key. Replace it.</div>}
      {info?.today && <div className="model-key-sub" data-testid="openrouter-today">{info.today.used} of {info.today.limit} free
        requests used today, shared by all of these. Resets at midnight UTC.</div>}
      {info && <ol className="free-models">{info.models.map((m) => (
        <li key={m.id} className={m.offered ? "" : "gone"}>
          <span>{m.name}</span>
          <span className="muted">{m.offered ? `${m.sees ? "Sees the screen" : "Text only"} · ${m.data}` : "Not free right now, skipped"}</span>
        </li>))}</ol>}
      {error && <div className="model-key-error" role="alert">{error}</div>}
      <div className="model-key-actions">
        <button type="button" className="ghost" onClick={() => setEditing(true)} disabled={busy}>Replace OpenRouter key</button>
        <button type="button" className="ghost" onClick={() => void remove()} disabled={busy} data-testid="openrouter-remove">Remove OpenRouter key</button>
      </div>
    </section>
  );
}
