"""Wake-word detection for "Raven" with Vosk (offline, Apache 2.0), no custom training.

The recogniser's vocabulary is restricted to ["raven", "[unk]"]: every other sound is "unknown". Two trigger
strategies (chosen by the evaluation in docs/test-plan.md):
  final    fire when Vosk ends an utterance containing "raven" with word confidence >= min_conf
  partial  fire as soon as an interim hypothesis contains "raven" (lower latency, more false triggers)
Audio: 16 kHz, 16-bit mono PCM bytes. Nothing is stored; the detector only returns True/False per chunk.
"""

from __future__ import annotations

import json
from pathlib import Path

KEYWORD = "raven"
# Sound-alikes the recogniser may choose instead of "raven" (vocabulary "decoys"). The evaluation's held-out
# near-miss set deliberately uses other words, so the reported false-trigger rate is not flattered by this list.
DECOYS = ["heaven", "haven", "seven", "even", "raving", "ravine", "robin", "rain", "craven", "rave", "ray", "radio",
          "rabbit", "travel", "gravel", "brave"]


class VoskWake:
    def __init__(self, model_dir: str | Path, *, strategy: str = "final", min_conf: float = 0.7, sample_rate: int = 16000,
                 vocab: str = "decoys"):
        from vosk import KaldiRecognizer, Model, SetLogLevel

        SetLogLevel(-1)
        if strategy not in ("final", "partial"):
            raise ValueError("strategy must be 'final' or 'partial'")
        self.strategy = strategy
        self.min_conf = min_conf
        self.sample_rate = sample_rate
        self._model = Model(str(model_dir))
        if vocab not in ("keyword", "decoys", "open"):
            raise ValueError("vocab must be 'keyword', 'decoys' or 'open'")
        self.vocab = vocab
        grammar = {"keyword": [KEYWORD, "[unk]"], "decoys": [KEYWORD, *DECOYS, "[unk]"]}.get(vocab)
        # "open": the model's full English vocabulary; "raven" must be recognised as itself among all words.
        if grammar:
            self._make = lambda: KaldiRecognizer(self._model, sample_rate, json.dumps(grammar))
        else:
            self._make = lambda: KaldiRecognizer(self._model, sample_rate)
        self.rec = self._make()
        self.rec.SetWords(True)
        self.last_confidence: float | None = None

    def reset(self) -> None:
        self.rec = self._make()
        self.rec.SetWords(True)

    def feed(self, pcm: bytes) -> bool:
        """Feed a chunk of audio. Returns True once when "Raven" is detected (the recogniser is then reset)."""
        if self.rec.AcceptWaveform(pcm):
            words = json.loads(self.rec.Result()).get("result", [])
            hits = [w for w in words if w.get("word") == KEYWORD and w.get("conf", 0) >= self.min_conf]
            if hits:
                self.last_confidence = max(w["conf"] for w in hits)
                self.reset()
                return True
            return False
        if self.strategy == "partial" and KEYWORD in json.loads(self.rec.PartialResult()).get("partial", "").split():
            self.last_confidence = None
            self.reset()
            return True
        return False

    def flush(self) -> bool:
        """End of stream: evaluate whatever is pending."""
        words = json.loads(self.rec.FinalResult()).get("result", [])
        hit = any(w.get("word") == KEYWORD and w.get("conf", 0) >= self.min_conf for w in words)
        self.reset()
        return hit
