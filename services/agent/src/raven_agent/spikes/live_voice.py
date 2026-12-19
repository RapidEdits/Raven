"""Live microphone spike (milestone 5). Run by the user: scripts/spike-voice.ps1.

Listens on the default microphone (16 kHz mono), waits for "Raven" (Vosk, decoy vocabulary), then records the
command until about 1 s of silence (max 10 s), transcribes it locally with faster-whisper and prints the raw and
cleaned transcript with timings. Everything runs on this PC; nothing is sent anywhere.

Privacy: audio is processed in memory and discarded. Only text and timings go to the report. With --save-audio
(an explicit opt-in) each command is also saved as a WAV under the eval folder for later evaluation.

Use it two ways:
  * wake test:   say "Raven, <command>" repeatedly (the plan asks for 30 attempts per condition: quiet, noisy, far)
  * false-alarm: leave it running during normal talk, calls or video; every wake that you did not intend counts
"""

from __future__ import annotations

import argparse
import json
import queue
import time
import wave
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

RATE = 16000
BLOCK = 1600  # 0.1 s


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", required=True)
    ap.add_argument("--minutes", type=float, default=5)
    ap.add_argument("--report", required=True)
    ap.add_argument("--save-audio", default="")
    ap.add_argument("--min-conf", type=float, default=0.7)
    args = ap.parse_args(argv)

    import sounddevice as sd
    from faster_whisper import WhisperModel

    from ..voice.cleanup import clean
    from ..voice.wake import VoskWake

    models = Path(args.models)
    print("Loading models…", flush=True)
    wake = VoskWake(models / "vosk-model-small-en-us-0.15", min_conf=args.min_conf, vocab="decoys")
    stt = WhisperModel(str(models / "faster-whisper-base.en"), device="cpu", compute_type="int8")
    q: queue.Queue[bytes] = queue.Queue()

    def callback(indata, frames, t, status):  # audio thread: copy and hand over, nothing else
        q.put(bytes(indata))

    events = []
    end = time.monotonic() + args.minutes * 60
    save = Path(args.save_audio) if args.save_audio else None
    if save:
        save.mkdir(parents=True, exist_ok=True)
    try:
        stream = sd.RawInputStream(samplerate=RATE, blocksize=BLOCK, channels=1, dtype="int16", callback=callback)
    except Exception as exc:
        print(f"Could not open the microphone: {type(exc).__name__}: {exc}")
        print("Check Windows Settings > Privacy & security > Microphone (allow desktop apps).")
        return 2
    print(f"Listening for 'Raven' for {args.minutes:g} min. Microphone is ON. Ctrl+C to stop early.", flush=True)
    with stream:
        while time.monotonic() < end:
            try:
                chunk = q.get(timeout=0.5)
            except queue.Empty:
                continue
            if not wake.feed(chunk):
                continue
            t_wake = time.monotonic()
            print(f"\n[{datetime.now():%H:%M:%S}] WAKE (confidence {wake.last_confidence:.2f}) - speak your command…", flush=True)
            # Record until ~1 s of silence after speech, or 10 s.
            audio, silent, heard = [], 0, False
            noise = None
            while time.monotonic() - t_wake < 10:
                try:
                    c = q.get(timeout=0.5)
                except queue.Empty:
                    continue
                audio.append(c)
                level = float(np.sqrt(np.mean(np.frombuffer(c, dtype=np.int16).astype(np.float32) ** 2)))
                noise = level if noise is None else min(noise, level)
                loud = level > max(400.0, (noise or 0) * 3)
                heard = heard or loud
                silent = 0 if loud else silent + 1
                if heard and silent >= 10:
                    break
            t_rec = time.monotonic()
            pcm = b"".join(audio)
            samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
            segments, _ = stt.transcribe(samples, language="en", beam_size=1, vad_filter=True)
            raw = " ".join(s.text.strip() for s in segments).strip()
            t_stt = time.monotonic()
            c = clean(raw) if raw else None
            ev = {"t": datetime.now(timezone.utc).isoformat(timespec="seconds"), "wake_conf": wake.last_confidence,
                  "record_s": round(t_rec - t_wake, 2), "stt_s": round(t_stt - t_rec, 2), "raw": raw,
                  "cleaned": c.text if c else "", "changes": c.changes if c else [], "problems": c.problems if c else []}
            events.append(ev)
            print(f"  heard:   {raw or '(nothing)'}\n  cleaned: {ev['cleaned']}\n  timing:  recorded {ev['record_s']} s, "
                  f"transcribed in {ev['stt_s']} s{'  PROBLEMS: ' + '; '.join(ev['problems']) if ev['problems'] else ''}",
                  flush=True)
            if save:
                with wave.open(str(save / f"cmd_{len(events):03d}.wav"), "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(RATE)
                    w.writeframes(pcm)
            wake.reset()
    Path(args.report).write_text(json.dumps({"minutes": args.minutes, "wakes": len(events), "events": events}, indent=1),
                                 encoding="utf-8")
    print(f"\nDone: {len(events)} wake(s) in {args.minutes:g} min. Report: {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
