"""Local speech-to-text with name hints (D052, D053).

faster-whisper base.en mishears rare names ("Kangchenjunga" -> "Cancinjunga"). Names the user is likely to say
are already in the chat: document titles, table titles and text cells. They are passed to the decoder as a short
prompt so it prefers those spellings. Everything stays on the device; only text leaves via the normal task path.
"""

from __future__ import annotations

import re
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import numpy as np

MAX_PROMPT_CHARS = 200  # well under Whisper's 224-token prompt window
DEFAULT_LIMIT = 30
SAMPLE_RATE = 16000

HintMode = Literal["prompt", "hotwords", "off"]

_URL = re.compile(r"(?:https?://|www\.)\S+", re.I)
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9'\-]*")
_SENTENCE_END = re.compile(r"[.!?:;]\s*$")

# Capitalised only because they start a sentence or a cell; never names on their own.
COMMON_WORDS = frozenset("""
a an the and or but if then than so of to in on at by for from with without about into over under as is are was
were be been being it its this that these those there here i you he she we they me my your our their his her
do does did not no yes never always please can could would should will shall may might must just also only very
add set sort open close pause stop resume compare make create change update delete remove send email write read
find search show list book check see price prices total table row rows column columns document file task new old
what when where which who why how all any some each every more most less least first last next previous best
""".split())


def _name_like(tok: str) -> bool:
    if tok.isdigit():
        return False
    if any(c.isdigit() for c in tok):
        return any(c.isupper() for c in tok)  # K2, RTX4090; not "12th" or "4pm"
    return tok[0].isupper() and tok.lower() not in COMMON_WORDS


def _phrases(text: str) -> list[str]:
    text = _URL.sub(" ", text)
    out: list[str] = []
    run: list[str] = []
    last_end = 0
    for m in _TOKEN.finditer(text):
        gap = text[last_end:m.start()]
        if run and gap.strip():  # punctuation such as a comma ends a multi-word name
            out.append(" ".join(run))
            run = []
        tok = m.group().strip("'-")
        if tok and _name_like(tok):
            run.append(tok)
        elif run:
            out.append(" ".join(run))
            run = []
        last_end = m.end()
    if run:
        out.append(" ".join(run))
    return out


def name_hints(texts: Iterable[str], limit: int = DEFAULT_LIMIT) -> list[str]:
    """Distinct name-like phrases, most frequent first, then by first appearance."""
    counts: dict[str, int] = {}
    first: dict[str, tuple[int, str]] = {}
    order = 0
    for text in texts:
        if not isinstance(text, str):
            continue
        for phrase in _phrases(text):
            key = phrase.lower()
            counts[key] = counts.get(key, 0) + 1
            if key not in first:
                first[key] = (order, phrase)
                order += 1
    ranked = sorted(counts, key=lambda k: (-counts[k], first[k][0]))
    return [first[k][1] for k in ranked[:limit]]


def document_hints(docs: Iterable[Any], limit: int = DEFAULT_LIMIT) -> list[str]:
    """Names from documents (documents.model.Document): titles and text-column cells. URLs and numbers are skipped."""
    texts: list[str] = []
    for doc in docs:
        texts.append(doc.title)
        for table in doc.tables:
            if table.title:
                texts.append(table.title)
            text_cols = [c.key for c in table.columns if c.type == "text"]
            for row in table.rows:
                for key in text_cols:
                    cell = row.cells.get(key)
                    if cell is not None and isinstance(cell.value, str):
                        texts.append(cell.value)
    return name_hints(texts, limit=limit)


def _bounded_join(hints: Sequence[str], prefix: str, suffix: str) -> str | None:
    picked: list[str] = []
    for h in hints:
        candidate = prefix + ", ".join([*picked, h]) + suffix
        if len(candidate) > MAX_PROMPT_CHARS:
            break
        picked.append(h)
    return prefix + ", ".join(picked) + suffix if picked else None


def stt_prompt(hints: Sequence[str]) -> str | None:
    return _bounded_join(hints, "Names: ", ".")


def model_location(data_dir: Path, name: str) -> str:
    """Raven keeps its approved speech models in <data_dir>/models (faster-whisper-base.en); a name or path otherwise."""
    local = Path(data_dir) / "models" / f"faster-whisper-{name}"
    return str(local) if local.is_dir() else name


@dataclass
class Transcript:
    text: str
    hints: list[str] = field(default_factory=list)
    seconds: float = 0.0
    audio_seconds: float = 0.0


class Transcriber:
    """Wraps a faster-whisper model (or a test double with the same transcribe signature)."""

    partials = True  # quick enough to also transcribe while the user is still speaking

    def __init__(self, model: Any, mode: HintMode = "prompt", beam_size: int = 1, vad_filter: bool = True) -> None:
        self.model = model
        self.mode = mode
        self.beam_size = beam_size
        self.vad_filter = vad_filter

    @classmethod
    def load(cls, model_dir: Path, mode: HintMode = "prompt", **kw: Any) -> "Transcriber":
        from faster_whisper import WhisperModel

        return cls(WhisperModel(str(model_dir), device="cpu", compute_type="int8"), mode=mode, **kw)

    def warm(self) -> None:
        """Run once on silence, so the first real sentence does not pay for the start."""
        segments, _ = self.model.transcribe(np.zeros(SAMPLE_RATE, dtype=np.float32), language="en", beam_size=1)
        list(segments)

    def _hint_args(self, hints: Sequence[str]) -> dict[str, str]:
        if self.mode == "prompt":
            p = stt_prompt(hints)
            return {"initial_prompt": p} if p else {}
        if self.mode == "hotwords":
            h = _bounded_join(hints, "", "")
            return {"hotwords": h} if h else {}
        return {}

    def transcribe_samples(self, samples: np.ndarray, hints: Sequence[str] = ()) -> Transcript:
        # Always samples, never a path: faster-whisper's file decoder fails with the installed PyAV (D052).
        t0 = time.perf_counter()
        segments, info = self.model.transcribe(samples, language="en", beam_size=self.beam_size,
                                               vad_filter=self.vad_filter, **self._hint_args(hints))
        text = " ".join(s.text.strip() for s in segments).strip()
        return Transcript(text=text, hints=list(hints), seconds=round(time.perf_counter() - t0, 3),
                          audio_seconds=round(float(getattr(info, "duration", 0.0)), 2))

    def transcribe_pcm(self, pcm: bytes, hints: Sequence[str] = ()) -> Transcript:
        """16 kHz mono 16-bit little-endian PCM."""
        samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        return self.transcribe_samples(samples, hints)
