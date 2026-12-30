import { useRef, useState, type FormEvent } from "react";
import { ModelKey } from "./ModelKey";
import { ModelSwitch } from "./ModelSwitch";
import { OpenRouterKey } from "./OpenRouterKey";
import { SpeechModel } from "./SpeechModel";
import { Icon } from "./Icons";
import type { Preferences, ServiceStatus } from "./global";

export function AgentSettings({ status, refresh }: { status: ServiceStatus; refresh: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [open, setOpen] = useState(false);
  const prefs = status.preferences;
  if (!prefs) return null;

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setSaving(true);
    try {
      const r = await window.raven.preferences({
        speed: data.get("speed") as Preferences["speed"],
        shortcut: String(data.get("shortcut")),
        instructions: String(data.get("instructions")).trim(),
        notch: data.has("notch"),
        vision: status.screen_vision ? data.has("vision") : !!prefs?.vision,
        live: status.live_ready && !status.free_vision ? data.has("live") : !!prefs?.live,
      });
      if (!r.ok) return setError(r.error.message);
      refresh();
      dialog.current?.close();
    } catch (cause) {
      setError(String(cause));
    } finally {
      setSaving(false);
    }
  }

  return <>
    <button className="icon-button settings" type="button" title="Settings" aria-label="Settings" onClick={() => {
      setError("");
      dialog.current?.querySelector("form")?.reset();
      dialog.current?.showModal();
      setOpen(true);
    }}><Icon name="tune" /></button>
    <dialog ref={dialog} aria-label="Settings" onClose={() => setOpen(false)}>
      <div className="dialog-head"><strong>Settings</strong>
        <button type="button" className="icon-button" aria-label="Close settings" onClick={() => dialog.current?.close()}><Icon name="close" /></button>
      </div>
      <ModelSwitch status={status} onChanged={refresh} />
      <form onSubmit={save}>
        <label className="check"><input name="notch" type="checkbox" defaultChecked={prefs.notch} /> Show Raven at the top of the screen</label>
        <label>Shortcut to open Raven
          <select name="shortcut" defaultValue={prefs.shortcut}>
            <option value="Control+Alt+R">Ctrl + Alt + R</option>
            <option value="Control+Shift+Space">Ctrl + Shift + Space</option>
            <option value="Alt+Space">Alt + Space</option>
            <option value="off">Off</option>
          </select>
        </label>
        {status.shortcutAvailable === false && <span role="alert">Shortcut unavailable. Choose another combination.</span>}
        <label>Mouse and typing speed
          <select name="speed" defaultValue={prefs.speed}>
            <option value="deliberate">Deliberate</option>
            <option value="balanced">Balanced</option>
            <option value="fast">Fast</option>
          </select>
        </label>
        <label>How Raven should work, for every agent
          <textarea name="instructions" rows={3} defaultValue={prefs.instructions} maxLength={1200}
            placeholder="Preferred apps and working style" />
        </label>
        <label className="check"><input name="vision" type="checkbox" disabled={!status.screen_vision}
          defaultChecked={status.screen_vision && prefs.vision} /> Share my live screen with the model while it works</label>
        <label className="check"><input key={String(status.live_ready)} name="live" type="checkbox" disabled={!status.live_ready || !!status.free_vision}
          defaultChecked={status.live_ready && prefs.live} /> Live: keep one connection open for faster steps</label>
        <span className="muted">{status.provider === "openai"
          ? "Not used with GPT-6.1 Terra: it gets the newest pictures of your live screen with every step."
          : status.free_vision
          ? "Free models that see the screen drive PC tasks, watching the live screen. Live is used only when no such model is set up."
          : status.live_ready
            ? "For PC tasks. Needs screen sharing above. If the live connection fails, Raven goes on step by step."
            : "Live needs a Gemini key."}</span>
        <span className="muted">Password managers, terminals, system settings and Raven itself are blacked out. Other visible windows are not.</span>
        <span className="muted">{status.browser?.connected ? "Chrome is connected." : "Chrome is not connected. Add the Raven extension to let agents use tabs directly."}</span>
        <span className="muted">Instructions and PC settings apply when starting or resuming a task.</span>
        {error && <span role="alert">{error}</span>}
        <div className="actions">
          {status.desktop_control && <button type="button" className="text clear-marks" onClick={() => void window.raven.clearMarks().then((r) => {
            if (!r.ok) setError(r.error.message);
          })}>Clear marks on the screen</button>}
          <button type="button" onClick={() => dialog.current?.close()}>Cancel</button>
          <button type="submit" className="primary" disabled={saving}>Save</button>
        </div>
      </form>
      {open && <SpeechModel />}
      <ModelKey status={status} onChanged={refresh} />
      {!status.model_choice && <OpenRouterKey status={status} onChanged={refresh} />}
    </dialog>
  </>;
}
