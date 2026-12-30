import { useState } from "react";
import type { ServiceStatus } from "./global";

const NAMES = { openai: "GPT", gemini: "Gemini" };

/** D102: pick the model for the next task. It applies at once; a running task keeps the model it started with. */
export function ModelSwitch({ status, onChanged }: { status: ServiceStatus; onChanged: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (status.simulated || !status.models) return null;

  async function pick(provider: "openai" | "gemini") {
    setBusy(true);
    setError("");
    const r = await window.raven.chooseModel(provider);
    setBusy(false);
    if (!r.ok) setError(r.error.message);
    else if (r.data.problem) setError(r.data.problem);
    onChanged();
  }

  return (
    <fieldset className="model-switch" disabled={busy}>
      <legend>Model</legend>
      <div>
        {status.models.map((m) => (
          <label key={m.provider}>
            <input type="radio" name="model" value={m.provider} checked={status.model_choice === m.provider}
              disabled={!m.ready} onChange={() => void pick(m.provider)} data-testid={`model-${m.provider}`} />
            <span><strong>{NAMES[m.provider]}</strong><small>{m.ready ? m.model : "Not set up"}</small></span>
          </label>
        ))}
      </div>
      <span className="muted">Switches right away, for your next task. A task that is already running keeps its model.</span>
      {error && <span role="alert">{error}</span>}
    </fieldset>
  );
}
