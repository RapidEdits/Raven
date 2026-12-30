import { useState, type FormEvent } from "react";
import type { ServiceStatus } from "./global";

/** Manage saved credentials separately from the active provider. */
export function ModelKey({ status, onChanged }: { status: ServiceStatus | null; onChanged: () => void }) {
  const [editing, setEditing] = useState(false);
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const saved = status?.openai?.configured;
  const model = status?.model?.replace(/^(gemini|openai|openrouter|experiential):/, "");
  const primary = status?.primary_model ?? "";
  const gemini = status?.provider === "gemini" || (!!status?.openrouter?.configured && primary.startsWith("gemini:"));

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

  const own = status?.openrouter?.configured && !status.model_choice ? "Gemini first, then OpenRouter" : "Gemini only";
  if (status?.simulated) return null;

  if ((saved || gemini) && !editing) {
    return (
      <section className="model-key" aria-label="Model">
        <div className="model-key-line"><span className={status?.ready ? "dot ok" : "dot"} aria-hidden="true" />
          <span>{status?.ready ? "Using" : "Configured"} <strong>{model ?? status?.provider}</strong></span></div>
        <div className="model-key-sub">{gemini
          ? saved ? `${own} · OpenAI key saved and inactive` : own
          : status?.provider === "openai" ? "For everything Raven does, billed to your OpenAI account" : "OpenAI key saved"}</div>
        {saved && <div className="model-key-actions">
          <button className="ghost" onClick={() => setEditing(true)} disabled={busy}>Replace OpenAI key</button>
          <button className="ghost" onClick={() => void remove()} disabled={busy} data-testid="openai-remove">Remove OpenAI key</button>
        </div>}
      </section>
    );
  }

  if (!editing) {
    return (
      <section className="model-key" aria-label="Model">
        <div className="model-key-sub">{model ?? "No model configured"}</div>
        <button onClick={() => setEditing(true)} data-testid="openai-add">Use my OpenAI key</button>
      </section>
    );
  }

  return (
    <form className="model-key" onSubmit={save} aria-label="OpenAI key">
      <label htmlFor="openai-key">OpenAI API key</label>
      <input id="openai-key" data-testid="openai-key" type="password" autoComplete="off" spellCheck={false}
        placeholder="sk-…" value={key} onChange={(e) => setKey(e.target.value)} disabled={busy} autoFocus />
      <div className="model-key-sub">Checked with OpenAI, then kept in Windows Credential Manager. {gemini ? "Gemini will stay active." : "Raven uses GPT-6.1 Terra, billed to your OpenAI account."}</div>
      {error && <div className="model-key-error" role="alert">{error}</div>}
      <div className="model-key-actions">
        <button type="submit" className="primary" disabled={busy || key.trim().length < 20} data-testid="openai-save">
          {busy ? "Checking…" : "Save"}</button>
        <button type="button" className="ghost" onClick={() => { setEditing(false); setError(null); setKey(""); }} disabled={busy}>Cancel</button>
      </div>
    </form>
  );
}
