"""Synthetic (TTS) audio corpus for offline wake-word and speech-to-text evaluation (milestone 5).

LABELLED SYNTHETIC: generated with the Windows SAPI voices installed on this machine (offline, no download).
It is useful to compare engines and catch regressions; it does NOT replace the plan's real-microphone evaluation
(30 wake attempts per condition, >= 2 h of real negative audio).

Output (16 kHz, 16-bit mono WAV) under <out>/:
  positives/   "Raven" alone and "Raven, <command>" in each voice, at 5 speaking rates, clean and with noise
  nearmiss/    sound-alike words and phrases that must NOT wake Raven (haven, raving, ravine, heaven, ...)
  negative/    long continuous speech without the wake word, for false activations per hour
  commands/    spoken commands with known transcripts, for speech-to-text and cleanup checks
  manifest.json  every file with its label, voice, rate, noise and expected text
"""

from __future__ import annotations

import argparse
import json
import re
import wave
from pathlib import Path

import numpy as np

RATES = [-3, -1, 0, 2, 4]
COMMANDS = [
    "open Wikipedia", "compare three laptops", "pause the task", "make a table with the prices",
    "change the price of Dell to twelve thousand", "do not send the email",
]
NEAR_MISSES = [
    "haven", "raving", "ravine", "heaven", "seven", "even", "ray when", "robin", "rain", "raisin",
    "the craven knight", "a safe haven", "we were raving about it", "seven of them", "even then",
]
# Held out: NOT in voice.wake.DECOYS, so false triggers on these are measured fairly.
HOLDOUT_NEAR_MISSES = ["graven", "maven", "ravioli", "Rachel", "reverend", "rebel", "Kevin", "driven", "eleven", "Steven",
                       "oven", "never"]
SPOKEN_COMMANDS = [
    ("Schedule the review for Tuesday, no, Wednesday at 4 pm", "schedule the review for wednesday at 4 pm"),
    ("Do not send the email to Priya yet", "do not send the email to priya yet"),
    ("Set the price of the Dell laptop to 12000 rupees", "set the price of the dell laptop to 12000 rupees"),
    ("Compare Mount Everest, K2 and Kangchenjunga", "compare mount everest k2 and kangchenjunga"),
    ("Add a row for Lenovo with price 65000", "add a row for lenovo with price 65000"),
    ("Sort the table by price, highest first", "sort the table by price highest first"),
    ("Pause the task and open the document", "pause the task and open the document"),
    ("Never share my password with anyone", "never share my password with anyone"),
]


def _sapi():
    import comtypes.client

    return comtypes.client.CreateObject("SAPI.SpVoice")


def speak_to_wav(text: str, path: Path, voice_name: str, rate: int) -> None:
    import comtypes.client

    v = _sapi()
    voices = v.GetVoices()
    for i in range(voices.Count):
        if voice_name in voices.Item(i).GetDescription():
            v.Voice = voices.Item(i)
            break
    v.Rate = rate
    stream = comtypes.client.CreateObject("SAPI.SpFileStream")
    fmt = comtypes.client.CreateObject("SAPI.SpAudioFormat")
    fmt.Type = 18  # SAFT16kHz16BitMono
    stream.Format = fmt
    path.parent.mkdir(parents=True, exist_ok=True)
    stream.Open(str(path), 3)  # SSFMCreateForWrite
    v.AudioOutputStream = stream
    v.Speak(text)
    stream.Close()


def add_noise(path: Path, out: Path, snr_db: float, seed: int) -> None:
    with wave.open(str(path), "rb") as w:
        rate, data = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
    power = np.mean(data ** 2) or 1.0
    noise = np.random.default_rng(seed).normal(0, np.sqrt(power / (10 ** (snr_db / 10))), data.shape)
    mixed = np.clip(data + noise, -32768, 32767).astype(np.int16)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(mixed.tobytes())


def duration_s(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()


def negative_text(root: Path, words: int) -> list[str]:
    """Readable prose without the wake word, from the project's own docs (paragraph chunks)."""
    chunks = []
    for p in sorted((root / "docs").glob("*.md")) + [root / "README.md"]:
        t = p.read_text(encoding="utf-8")
        t = re.sub(r"`[^`]*`|\[[^\]]*\]\([^)]*\)|[#*|>_\-]{1,}|https?://\S+", " ", t)
        t = re.sub(r"(?i)\braven\b", "the assistant", t)  # the negative set must not contain the wake word
        chunks += [c.strip() for c in re.split(r"\n\s*\n", t) if len(c.split()) > 12]
    out, n = [], 0
    for c in chunks:
        out.append(c)
        n += len(c.split())
        if n >= words:
            break
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--negative-minutes", type=float, default=30)
    args = ap.parse_args(argv)
    out = Path(args.out)
    voices = ["David", "Zira"]
    manifest = []

    for vi, voice in enumerate(voices):
        for rate in RATES:
            for ci, phrase in enumerate(["Raven"] + [f"Raven, {c}" for c in COMMANDS]):
                p = out / "positives" / f"{voice}_r{rate}_{ci}.wav"
                speak_to_wav(phrase, p, voice, rate)
                manifest.append({"file": str(p.relative_to(out)), "label": "wake", "voice": voice, "rate": rate, "noise": None, "text": phrase})
                n = p.with_name(p.stem + "_snr10.wav")
                add_noise(p, n, 10, seed=vi * 1000 + (rate + 10) * 10 + ci)
                manifest.append({"file": str(n.relative_to(out)), "label": "wake", "voice": voice, "rate": rate, "noise": "white SNR 10 dB", "text": phrase})
            for ni, phrase in enumerate(NEAR_MISSES):
                if rate not in (-1, 0, 2):
                    continue
                p = out / "nearmiss" / f"{voice}_r{rate}_{ni}.wav"
                speak_to_wav(phrase, p, voice, rate)
                manifest.append({"file": str(p.relative_to(out)), "label": "nearmiss", "voice": voice, "rate": rate, "noise": None, "text": phrase})
        for rate in (-1, 0, 2):
            for hi, phrase in enumerate(HOLDOUT_NEAR_MISSES):
                p = out / "holdout" / f"{voice}_r{rate}_{hi}.wav"
                speak_to_wav(phrase, p, voice, rate)
                manifest.append({"file": str(p.relative_to(out)), "label": "holdout", "voice": voice, "rate": rate,
                                 "noise": None, "text": phrase})
        for si, (spoken, expected) in enumerate(SPOKEN_COMMANDS):
            p = out / "commands" / f"{voice}_{si}.wav"
            speak_to_wav(spoken, p, voice, 0)
            manifest.append({"file": str(p.relative_to(out)), "label": "command", "voice": voice, "rate": 0, "noise": None,
                             "text": spoken, "expected": expected})

    words = int(args.negative_minutes * 150)  # SAPI default rate is about 150 words a minute
    texts = negative_text(Path(args.repo), words)
    half = len(texts) // 2
    for voice, part in zip(voices, [texts[:half], texts[half:]]):
        p = out / "negative" / f"{voice}_docs.wav"
        speak_to_wav(" ".join(part), p, voice, 0)
        manifest.append({"file": str(p.relative_to(out)), "label": "negative", "voice": voice, "rate": 0, "noise": None,
                         "seconds": round(duration_s(p), 1)})

    total_neg = sum(m.get("seconds", 0) for m in manifest if m["label"] == "negative")
    (out / "manifest.json").write_text(json.dumps({"synthetic": True, "engine": "Windows SAPI (David, Zira)",
                                                   "negative_seconds": total_neg, "files": manifest}, indent=1), encoding="utf-8")
    counts = {k: sum(1 for m in manifest if m["label"] == k) for k in ("wake", "nearmiss", "holdout", "command", "negative")}
    print(f"wrote {len(manifest)} files to {out}: {counts}; negative speech {total_neg / 60:.1f} min")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
