import { useState, type FormEvent } from "react";
import type { ServiceStatus } from "./global";

/** D078: paste an OpenAI key once; the service checks it with OpenAI, keeps it in Windows Credential Manager and uses
 *  GPT-6 Luna first. The key is never shown again, only whether one is saved. */
export function ModelKey({ status, onChanged }: { status: ServiceStatus | null; onChanged: () => void }) {
  const [editing, setEditing] = useState(false);
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const saved = status?.openai?.configured;

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const result = await window.raven.openaiKey("set", key.trim());
    setBusy(false);
    if (!result.ok) {
      setError(result.error.message);
      return;
    }
    setKey("");
    setEditing(false);
    onChanged();
  }

  async function remove() {
    setBusy(true);
    await window.raven.openaiKey("remove");
    setBusy(false);
    onChanged();
  }

  if (saved && !editing) {
    return (
      <section className="model-key" aria-label="Model">
        <div className="model-key-line"><span className="dot ok" aria-hidden="true" />
          <span>Using <strong>{status?.openai?.model ?? "OpenAI"}</strong></span></div>
        <div className="model-key-sub">Your OpenAI key · free models as fallback</div>
        <div className="model-key-actions">
          <button className="ghost" onClick={() => setEditing(true)} disabled={busy}>Replace key</button>
          <button className="ghost" onClick={() => void remove()} disabled={busy} data-testid="openai-remove">Remove</button>
        </div>
      </section>
    );
  }

  if (!editing) {
    return (
      <section className="model-key" aria-label="Model">
        <div className="model-key-sub">Free models in use</div>
        <button onClick={() => setEditing(true)} data-testid="openai-add">Use my OpenAI key</button>
      </section>
    );
  }

  return (
    <form className="model-key" onSubmit={save} aria-label="OpenAI key">
      <label htmlFor="openai-key">OpenAI API key</label>
      <input id="openai-key" data-testid="openai-key" type="password" autoComplete="off" spellCheck={false}
        placeholder="sk-…" value={key} onChange={(e) => setKey(e.target.value)} disabled={busy} autoFocus />
      <div className="model-key-sub">Checked with OpenAI, then kept in Windows Credential Manager. Raven uses GPT-6 Luna.</div>
      {error && <div className="model-key-error" role="alert">{error}</div>}
      <div className="model-key-actions">
        <button type="submit" className="primary" disabled={busy || key.trim().length < 20} data-testid="openai-save">
          {busy ? "Checking…" : "Save"}</button>
        <button type="button" className="ghost" onClick={() => { setEditing(false); setError(null); setKey(""); }} disabled={busy}>Cancel</button>
      </div>
    </form>
  );
}
