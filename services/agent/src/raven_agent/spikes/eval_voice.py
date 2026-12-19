"""Offline voice evaluation on the SYNTHETIC corpus (spikes/synth_corpus.py). Results are labelled synthetic.

  wake: recall on "Raven" samples, false triggers on sound-alikes, false activations per hour on long speech,
        real-time factor, for each strategy / confidence threshold
  stt:  faster-whisper word error rate on the spoken commands, critical-field preservation after cleanup, latency
"""

from __future__ import annotations

import argparse
import json
import re
import time
import wave
from pathlib import Path

CHUNK = 3200  # 0.1 s at 16 kHz, 16-bit


def frames(path: Path) -> bytes:
    with wave.open(str(path), "rb") as w:
        return w.readframes(w.getnframes())


def run_wake(detector, pcm: bytes) -> int:
    hits = 0
    for i in range(0, len(pcm), CHUNK):
        hits += detector.feed(pcm[i:i + CHUNK])
    hits += detector.flush()
    return hits


def eval_wake(corpus: Path, model_dir: Path, manifest: list[dict]) -> list[dict]:
    from ..voice.wake import VoskWake

    results = []
    configs = [("keyword", 0.7), ("decoys", 0.5), ("decoys", 0.7), ("decoys", 0.9), ("open", 0.5), ("open", 0.7)]
    audio = {m["file"]: frames(corpus / m["file"]) for m in manifest if m["label"] in ("wake", "nearmiss", "holdout", "negative")}
    for vocab, conf in configs:
        strategy = "final"
        det = VoskWake(model_dir, strategy=strategy, min_conf=conf, vocab=vocab)
        t0 = time.perf_counter()
        seconds = 0.0
        pos = [m for m in manifest if m["label"] == "wake"]
        caught = 0
        missed_examples = []
        for m in pos:
            det.reset()
            pcm = audio[m["file"]]
            seconds += len(pcm) / 32000
            if run_wake(det, pcm) > 0:
                caught += 1
            elif len(missed_examples) < 6:
                missed_examples.append(f"{m['voice']} r{m['rate']} {m['noise'] or 'clean'}: {m['text']}")
        near = [m for m in manifest if m["label"] == "nearmiss"]
        near_hits = []
        for m in near:
            det.reset()
            pcm = audio[m["file"]]
            seconds += len(pcm) / 32000
            if run_wake(det, pcm) > 0:
                near_hits.append(m["text"])
        hold = [m for m in manifest if m["label"] == "holdout"]
        hold_hits = []
        for m in hold:
            det.reset()
            pcm = audio[m["file"]]
            seconds += len(pcm) / 32000
            if run_wake(det, pcm) > 0:
                hold_hits.append(m["text"])
        neg_hits, neg_seconds = 0, 0.0
        for m in [m for m in manifest if m["label"] == "negative"]:
            det.reset()
            pcm = audio[m["file"]]
            neg_seconds += len(pcm) / 32000
            neg_hits += run_wake(det, pcm)
        seconds += neg_seconds
        elapsed = time.perf_counter() - t0
        clean = [m for m in pos if not m["noise"]]
        noisy = [m for m in pos if m["noise"]]
        results.append({
            "vocab": vocab, "strategy": strategy, "min_conf": conf,
            "recall": round(caught / len(pos), 3),
            "recall_detail": f"{caught}/{len(pos)} (clean {len(clean)}, noisy {len(noisy)} samples)",
            "missed_examples": missed_examples,
            "nearmiss_false_triggers": f"{len(near_hits)}/{len(near)}", "nearmiss_triggered_by": sorted(set(near_hits)),
            "holdout_false_triggers": f"{len(hold_hits)}/{len(hold)}", "holdout_triggered_by": sorted(set(hold_hits)),
            "negative_minutes": round(neg_seconds / 60, 1), "negative_false_activations": neg_hits,
            "false_activations_per_hour": round(neg_hits / (neg_seconds / 3600), 2) if neg_seconds else None,
            "real_time_factor": round(elapsed / seconds, 4),
        })
        print(json.dumps(results[-1]))
    return results


def _norm(s: str) -> list[str]:
    s = s.lower().replace(",", "")
    s = re.sub(r"[^\w\s']", " ", s)
    return s.split()


def wer(ref: str, hyp: str) -> float:
    r, h = _norm(ref), _norm(hyp)
    d = [[0] * (len(h) + 1) for _ in range(len(r) + 1)]
    for i in range(len(r) + 1):
        d[i][0] = i
    for j in range(len(h) + 1):
        d[0][j] = j
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (r[i - 1] != h[j - 1]))
    return d[len(r)][len(h)] / max(1, len(r))


def eval_stt(corpus: Path, model_dir: Path, manifest: list[dict]) -> dict:
    from faster_whisper import WhisperModel

    from ..voice.cleanup import clean

    t0 = time.perf_counter()
    model = WhisperModel(str(model_dir), device="cpu", compute_type="int8")
    load_s = time.perf_counter() - t0
    rows = []
    for m in [m for m in manifest if m["label"] == "command"]:
        t = time.perf_counter()
        # Pass samples, not a path: avoids faster-whisper's PyAV file decoding (version mismatch on this setup).
        import numpy as np
        samples = np.frombuffer(frames(corpus / m["file"]), dtype=np.int16).astype(np.float32) / 32768.0
        segments, info = model.transcribe(samples, language="en", beam_size=1, vad_filter=False)
        text = " ".join(s.text.strip() for s in segments).strip()
        took = time.perf_counter() - t
        cleaned = clean(text).text
        rows.append({"file": m["file"], "spoken": m["text"], "heard": text, "cleaned": cleaned,
                     "wer_vs_spoken": round(wer(m["text"], text), 3), "seconds": round(took, 2),
                     "audio_seconds": round(info.duration, 2)})
        print(json.dumps(rows[-1]))
    avg = lambda k: round(sum(r[k] for r in rows) / len(rows), 3)  # noqa: E731
    return {"model": model_dir.name, "load_seconds": round(load_s, 1), "utterances": len(rows),
            "mean_wer": avg("wer_vs_spoken"), "mean_seconds": avg("seconds"), "mean_audio_seconds": avg("audio_seconds"),
            "rows": rows}


# Names a chat would plausibly hold in its documents (mountains, laptops, contacts). Several never appear in the
# spoken commands, so any of those in a transcript is a hint-induced insertion.
HINT_TEXTS = [
    "Himalayan peaks", "Mount Everest", "K2", "Kangchenjunga", "Lhotse", "Makalu",
    "Laptop prices", "Dell", "Lenovo", "HP", "Asus", "Apple",
    "Contacts", "Priya", "Arjun", "Meera",
]


def _has(text: str, name: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(name.lower())}(?!\w)", text.lower()) is not None


def eval_stt_hints(corpus: Path, model_dir: Path, manifest: list[dict]) -> dict:
    """T-STT-02: compare no hints, an initial prompt and hotwords on the same synthetic commands."""
    import numpy as np

    from ..voice.stt import Transcriber, name_hints, stt_prompt

    hints = name_hints(HINT_TEXTS)
    cmds = [m for m in manifest if m["label"] == "command"]
    audio = {m["file"]: np.frombuffer(frames(corpus / m["file"]), dtype=np.int16).astype(np.float32) / 32768.0
             for m in cmds}
    t = Transcriber.load(model_dir, mode="off", vad_filter=False)
    modes: dict = {}
    for mode in ("off", "prompt", "hotwords"):
        t.mode = mode
        rows, said, got, inserted, secs = [], 0, 0, [], 0.0
        for m in cmds:
            r = t.transcribe_samples(audio[m["file"]], hints)
            secs += r.seconds
            expected = [h for h in hints if _has(m["text"], h)]
            hit = [h for h in expected if _has(r.text, h)]
            extra = [h for h in hints if _has(r.text, h) and not _has(m["text"], h)]
            said += len(expected)
            got += len(hit)
            inserted += [f"{m['file']}: {h}" for h in extra]
            rows.append({"file": m["file"], "spoken": m["text"], "heard": r.text,
                         "wer": round(wer(m["text"], r.text), 3), "names_expected": expected, "names_heard": hit})
            print(mode, json.dumps(rows[-1]))
        modes[mode] = {"mean_wer": round(sum(r["wer"] for r in rows) / len(rows), 3),
                       "names_correct": f"{got}/{said}", "hint_insertions": inserted,
                       "mean_seconds": round(secs / len(rows), 3), "rows": rows}
    return {"model": model_dir.name, "hints": hints, "prompt": stt_prompt(hints), "modes": modes}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--only", choices=["wake", "stt", "stt-hints"], default=None)
    args = ap.parse_args(argv)
    corpus, models = Path(args.corpus), Path(args.models)
    manifest = json.loads((corpus / "manifest.json").read_text(encoding="utf-8"))["files"]
    report: dict = {"synthetic": True, "note": "Windows SAPI voices, not real microphone speech"}
    if args.only in (None, "wake"):
        report["wake"] = eval_wake(corpus, models / "vosk-model-small-en-us-0.15", manifest)
    if args.only in (None, "stt"):
        report["stt"] = eval_stt(corpus, models / "faster-whisper-base.en", manifest)
    if args.only == "stt-hints":
        report["stt_hints"] = eval_stt_hints(corpus, models / "faster-whisper-base.en", manifest)
    Path(args.report).write_text(json.dumps(report, indent=1), encoding="utf-8")
    print("report:", args.report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
