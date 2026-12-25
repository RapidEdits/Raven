import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icons";

export function CopyButton({ text }: { text: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  useEffect(() => {
    if (state === "idle") return;
    const timer = setTimeout(() => setState("idle"), 1800);
    return () => clearTimeout(timer);
  }, [state]);
  const label = state === "copied" ? "Copied" : state === "failed" ? "Copy failed" : "Copy reply";
  return <button type="button" className="icon-button copy" title={label} aria-label={label}
    onClick={async () => {
      try { await navigator.clipboard.writeText(text); setState("copied"); }
      catch { setState("failed"); }
    }}><Icon name={state === "copied" ? "check" : "copy"} size={15} /></button>;
}

function Asset({ path }: { path: string }) {
  const [error, setError] = useState("");
  const [image, setImage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const name = path.split(/[\\/]/).at(-1);
  const preview = name === "preview.png";

  async function show(action: "folder" | "preview") {
    setBusy(true);
    setError("");
    try {
      const result = await window.raven.showAsset(path, action);
      if (!result.ok) setError(result.error.message);
      else if (action === "preview" && result.data) {
        setImage(result.data);
        dialog.current?.showModal();
      }
    } catch {
      setError("Couldn’t display this file.");
    } finally {
      setBusy(false);
    }
  }

  return <div className="asset">
    <div className="asset-line" title={path}>
      <Icon name={preview ? "image" : "cube"} />
      <strong>{name}</strong>
      {preview && <button className="ghost" disabled={busy} onClick={() => void show("preview")}>Preview</button>}
      <button className="ghost" disabled={busy} onClick={() => void show("folder")}>
        Show in folder <Icon name="folder" size={15} />
      </button>
    </div>
    {error && <span role="alert">{error}</span>}
    {preview && <dialog ref={dialog} className="preview" aria-label="Model preview" onClose={() => setImage(null)}>
      <div className="dialog-head"><strong>Model preview</strong>
        <button className="icon-button" aria-label="Close preview" onClick={() => dialog.current?.close()}><Icon name="close" /></button>
      </div>
      {image && <img src={image} alt="Rendered views of the exported model" />}
    </dialog>}
  </div>;
}

// Keep model content as React text. Never interpret HTML, arbitrary links or shell commands.
function inline(text: string) {
  return text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/g).map((part, i) => {
    if (i % 2 === 0) return part;
    return part.startsWith("*") ? <strong key={i}>{part.slice(2,-2)}</strong> : <code key={i}>{part.slice(1,-1)}</code>;
  });
}

const asset = /([a-z]:[\\/][^`"<>\r\n]+?[\\/]Raven[\\/]Models[\\/][\w-]+-[a-f\d]{10}[\\/](?:model\.(?:glb|blend)|preview\.png))(`|\.|\s)*$/i;

export function Reply({ text }: { text: string }) {
  let fenced = false;
  return <>{text.split(/\r?\n/).map((line, i) => {
    if (line.startsWith("```")) { fenced = !fenced; return null; }
    if (fenced) return <div className="code-line" key={i}>{line || " "}</div>;
    const file = line.match(asset);
    if (file?.[1] && file.index !== undefined && file.index < 55 && !/[?!]/.test(line.slice(0, file.index))) {
      return <Asset key={i} path={file[1]} />;
    }
    const bullet = /^\s*[-*+]\s+/.test(line);
    const title = /^#{1,5}\s+/.test(line);
    const style = !line.trim() ? "break" : bullet ? "bullet" : title ? "heading" : "";
    return <div key={i} className={style}>{inline(line.replace(/^\s*(?:[-*+]|#{1,5})\s+/, ""))}</div>;
  })}</>;
}
