import { useCallback, useEffect, useState } from "react";
import type { VoiceModelStatus } from "./global";

const size = (bytes: number) => bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`;

/** D094: which speech model Raven uses, and its one-time download. `asked` is the notice after Talk without a model. */
export function SpeechModel({ asked = false, onClose }: { asked?: boolean; onClose?: () => void }) {
  const [info, setInfo] = useState<VoiceModelStatus | null>(null);
  const [error, setError] = useState<string | null>(null);

  const call = useCallback(async (action: "get" | "download" | "cancel") => {
    const r = await window.raven.voiceModel(action);
    if (r.ok) {
      setInfo(r.data);
      setError(null);
    } else setError(r.error.message);
  }, []);

  useEffect(() => {
    void call("get");
    const timer = setInterval(() => void call("get"), info?.downloading ? 500 : 5000);
    return () => clearInterval(timer);
  }, [call, info?.downloading]);

  if (!info) return error && asked ? <div className="notice bad" role="alert"><span>{error}</span></div> : null;
  const { offer, downloading, done, total } = info;
  const problem = error ?? info.error;
  const now = info.on_gpu ? "Raven uses the most accurate speech model, on your graphics card."
    : info.name === "small.en" ? "Raven uses the speech model for PCs without a large NVIDIA card."
    : info.ready ? "Raven uses a basic speech model." : "To talk to Raven, you need its speech model.";
  const text = downloading ? `Downloading the speech model: ${size(done)} of ${size(total)}.`
    : offer ? `${now} ${info.ready ? "A more accurate one fits this PC" : "It fits this PC"}: ${size(offer.bytes)}, downloaded once.`
    : asked ? "The speech model is ready. Press Talk." : now;
  const progress = downloading && <progress aria-label="Speech model download" max={total} value={done} />;
  const button = downloading
    ? <button type="button" className="ghost" onClick={() => void call("cancel")}>Stop download</button>
    : offer && <button type="button" className={asked ? "primary" : ""} onClick={() => void call("download")} data-testid="speech-download">
      {problem ? "Try again" : "Download"}</button>;

  if (asked) return (
    <div className="notice speech" role="status" data-testid="speech-model">
      <span>{text}{progress}{problem && <span className="model-key-error" role="alert">{problem}</span>}</span>
      {button}
      <button type="button" className="text" onClick={onClose}>{downloading || !offer ? "Close" : "Not now"}</button>
    </div>
  );
  return (
    <section className="model-key" aria-label="Speech" data-testid="speech-settings">
      <div className="model-key-line"><strong>Speech</strong></div>
      <div className="model-key-sub">{text} Your voice stays on this PC.</div>
      {progress}
      {problem && <div className="model-key-error" role="alert">{problem}</div>}
      {button && <div className="model-key-actions">{button}</div>}
    </section>
  );
}
