"""Streaming voice (Skydive S6): the microphone is cut into utterances on the PC, the growing utterance is
re-transcribed locally every ``partial_every`` seconds, and the words drive Raven's tasks while the user speaks:

- a partial of three or more words that whisper has stopped revising starts the task before the sentence ends;
  the finished sentence follows as a note, and the task may not finish until it arrives;
- speech while a task runs holds the task before its next action; the finished words redirect it
  ("no, the other one"), and "stop" or "cancel" stops it.

Audio never leaves the PC: only transcribed text reaches the task, and from there the model.
"""

from __future__ import annotations

import queue
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import Any

import numpy as np

from .cleanup import clean
from .stt import SAMPLE_RATE

STOP_WORDS = {"stop", "cancel", "never mind", "nevermind", "stop it", "stop that", "raven stop", "abort"}
# Whisper's usual output for noise or silence; never a request.
NOISE = {"", "you", "thank you", "thanks for watching", "thank you for watching", "bye", "okay", "hmm", "uh", "um"}
STILL_SPEAKING = ("\n\n[Raven, not the user: the user is still speaking and this request is unfinished. Start only with "
                  "steps that are already certain, such as focusing the app. Do not type any of these words yet; the "
                  "full sentence will follow.]")


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s']", " ", text.lower()).split())


class Segmenter:
    """Loudness-based utterance cutter. ``feed`` takes mono float32 blocks at 16 kHz and returns events:
    ("start", None) when speech begins, ("partial", audio) while it goes on, ("final", audio) after a pause."""

    def __init__(self, silence_end: float = 0.7, partial_every: float = 0.6, preroll: float = 0.3,
                 min_speech: float = 0.3, max_utterance: float = 20.0) -> None:
        self.silence_end, self.partial_every, self.min_speech = silence_end, partial_every, min_speech
        self.max_utterance = max_utterance
        self.preroll: deque[np.ndarray] = deque()
        self.preroll_seconds = preroll
        self.floor = 0.004  # noise floor (RMS), adapted while nobody speaks
        self.speaking = False
        self.audio: list[np.ndarray] = []
        self.voiced = self.silence = self.since_partial = self.length = 0.0

    def threshold(self) -> float:
        return max(0.012, self.floor * 3)

    def feed(self, block: np.ndarray) -> list[tuple[str, np.ndarray | None]]:
        seconds = len(block) / SAMPLE_RATE
        rms = float(np.sqrt(np.mean(np.square(block)))) if len(block) else 0.0
        loud = rms > self.threshold()
        if not self.speaking:
            if not loud:
                self.floor = 0.95 * self.floor + 0.05 * rms
                self.preroll.append(block)
                while sum(len(b) for b in self.preroll) / SAMPLE_RATE > self.preroll_seconds:
                    self.preroll.popleft()
                return []
            self.speaking, self.audio = True, [*self.preroll, block]
            self.preroll.clear()
            self.voiced, self.silence, self.since_partial, self.length = seconds, 0.0, 0.0, seconds
            return [("start", None)]
        self.audio.append(block)
        self.length += seconds
        self.since_partial += seconds
        self.voiced += seconds if loud else 0.0
        self.silence = 0.0 if loud else self.silence + seconds
        if self.silence >= self.silence_end or self.length >= self.max_utterance:
            self.speaking = False
            audio = np.concatenate(self.audio)
            self.audio = []
            return [("final", audio)] if self.voiced >= self.min_speech else [("final", None)]
        if self.since_partial >= self.partial_every and self.voiced >= 0.5:
            self.since_partial = 0.0
            return [("partial", np.concatenate(self.audio))]
        return []


class VoiceDriver:
    """What spoken words do to tasks. ``runner`` is the TaskRunner; calls must come from its event loop."""

    def __init__(self, runner: Any, chat_id: str, mode: str = "desktop") -> None:
        self.runner, self.chat_id, self.mode = runner, chat_id, mode
        self.task: str | None = None
        self.started_text: str | None = None  # this utterance started self.task early, with these words
        self.last_partial = ""
        self.partial = ""
        self.log: list[dict[str, Any]] = []  # what happened, for the status endpoint and live measurements

    def _running(self) -> bool:
        return self.task is not None and self.task in self.runner.active

    def _event(self, kind: str, text: str = "") -> None:
        self.log.append({"t": time.monotonic(), "kind": kind, "text": text, "task_id": self.task})
        del self.log[:-50]

    def _start(self, text: str) -> None:
        from ..tasks import TaskBusy  # local: tasks imports the agent, which this module does not need

        try:
            self.task = self.runner.start(self.chat_id, text, self.mode)
        except TaskBusy as exc:
            self.task = str(exc)  # a task the user started some other way: steer it instead
            self.runner.steer(self.task, text, redirect=True)
            self._event("steered", text)
            return
        self._event("started", text)

    def speech_started(self) -> None:
        self._event("speech")
        if self._running():
            self.runner.hold(self.task)  # stop before the next action; the words decide what comes next

    def on_partial(self, text: str) -> None:
        self.partial = text
        words, before = _norm(text), _norm(self.last_partial)
        self.last_partial = text
        if self.started_text is not None:
            if self._running():
                self.runner.expect(self.task, 2.5)  # still speaking: the task must not finish yet
            return
        now, then = words.split(), before.split()
        if self._running() or len(now) < 3 or not then or now[:len(then)] != then or words in NOISE:
            return  # too short, or whisper is still revising the words it already gave
        self.started_text = text  # whisper has stopped revising the start of the sentence: act on it now
        self._start(text + STILL_SPEAKING)
        if self._running():
            self.runner.expect(self.task, 2.5)

    def on_final(self, text: str) -> None:
        raw = text
        text = clean(text).text if text.strip() else ""
        words = _norm(text)
        started, self.started_text, self.last_partial, self.partial = self.started_text, None, "", ""
        if words in NOISE:
            if self._running():  # nothing was said after all: let the task go on
                self.runner.hold(self.task, 0)
                if started is not None:
                    self.runner.expect(self.task, 0)
            self._event("noise", raw)
            return
        if words in STOP_WORDS:
            if self._running():
                self.runner.cancel(self.task, "stopped by voice")
            self._event("stopped", text)
            return
        if started is not None:
            if not self._running():
                if words != _norm(started):
                    self._start(text)  # the early task already finished: run the whole request
                return
            if words == _norm(started):
                self.runner.expect(self.task, 0)
            else:  # an extension only adds to the plan; a revised start invalidates it
                self.runner.steer(self.task, f"The user finished the sentence: {text}",
                                  redirect=not words.startswith(_norm(started)))
            self._event("finished", text)
            return
        if self._running():
            self.runner.steer(self.task, text, redirect=True)
            self._event("redirected", text)
            return
        self._start(text)


class Listener:
    """Microphone (or any fed audio) -> Segmenter -> local transcription -> driver callbacks on ``post``."""

    def __init__(self, transcriber: Any, driver: VoiceDriver, post: Callable[[Callable[[], None]], None],
                 hints: list[str] | None = None) -> None:
        self.transcriber, self.driver, self.post = transcriber, driver, post
        self.hints = hints or []
        self.segmenter = Segmenter()
        self.blocks: queue.Queue[np.ndarray | None] = queue.Queue()
        self.jobs: queue.Queue[tuple[str, np.ndarray | None] | None] = queue.Queue()
        self.stream: Any = None
        # Cutting runs apart from transcription, so a new utterance is noticed (and a task held) at once.
        for target, name in ((self._cut, "raven-voice-cut"), (self._transcribe, "raven-voice-stt")):
            threading.Thread(target=target, name=name, daemon=True).start()

    def start_microphone(self, device: int | None = None) -> None:
        import sounddevice

        self.stream = sounddevice.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=800,
                                              device=device, callback=lambda data, *_: self.blocks.put(data[:, 0].copy()))
        self.stream.start()

    def feed(self, block: np.ndarray) -> None:
        self.blocks.put(np.asarray(block, dtype=np.float32))

    def stop(self) -> None:
        if self.stream is not None:
            self.stream.stop()
            self.stream.close()
            self.stream = None
        self.blocks.put(None)

    def _cut(self) -> None:
        while (block := self.blocks.get()) is not None:
            for kind, audio in self.segmenter.feed(block):
                if kind == "start":
                    self.post(self.driver.speech_started)
                else:
                    self.jobs.put((kind, audio))
        self.jobs.put(None)

    def _transcribe(self) -> None:
        while (job := self.jobs.get()) is not None:
            kind, audio = job
            if kind == "partial":
                if not self.jobs.empty():  # a newer partial or the final is waiting: this one is stale
                    continue
                text = self.transcriber.transcribe_samples(audio, self.hints).text
                self.post(lambda text=text: self.driver.on_partial(text))
            else:
                text = self.transcriber.transcribe_samples(audio, self.hints).text if audio is not None else ""
                self.post(lambda text=text: self.driver.on_final(text))
