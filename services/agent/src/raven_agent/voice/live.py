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
                  "steps that are already certain, such as focusing the app. Do not type any of these words or open an "
                  "address made from them yet; the full sentence will follow.]")


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s']", " ", text.lower()).split())


class Segmenter:
    """Loudness-based utterance cutter. ``feed`` takes mono float32 blocks at 16 kHz and returns events:
    ("start", None) when speech begins, ("partial", audio) while it goes on, ("pause", audio) at a short silence and
    ("final", audio) once the silence lasts. People stop for breath inside a request: cut at 0.7 s, theirs arrived in
    pieces (the user's records, 2026-12-26). The words heard at the pause are already acted on, so waiting costs little."""

    def __init__(self, silence_end: float = 1.3, pause: float = 0.45, partial_every: float = 0.6, preroll: float = 0.3,
                 min_speech: float = 0.3, max_utterance: float = 20.0) -> None:
        self.silence_end, self.partial_every, self.min_speech = silence_end, partial_every, min_speech
        self.max_utterance, self.pause = max_utterance, pause
        self.paused = False  # a "pause" was reported and nothing was said since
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
            self.paused = False
            return [("start", None)]
        self.audio.append(block)
        self.length += seconds
        self.since_partial += seconds
        self.voiced += seconds if loud else 0.0
        self.silence = 0.0 if loud else self.silence + seconds
        self.paused = self.paused and not loud
        if self.silence >= self.silence_end or self.length >= self.max_utterance:
            self.speaking = False
            audio = np.concatenate(self.audio)
            self.audio = []
            return [("final", audio)] if self.voiced >= self.min_speech else [("final", None)]
        if self.paused:
            return []  # nothing new to transcribe
        if self.silence >= self.pause and self.voiced >= self.min_speech:
            self.paused, self.since_partial = True, 0.0
            return [("pause", np.concatenate(self.audio))]
        if self.since_partial >= self.partial_every and self.voiced >= 0.5:
            self.since_partial = 0.0
            return [("partial", np.concatenate(self.audio))]
        return []


class VoiceDriver:
    """What spoken words do to tasks. ``runner`` is the TaskRunner; calls must come from its event loop."""

    def __init__(self, runner: Any, chat_id: str, mode: str = "desktop") -> None:
        self.runner, self.chat_id, self.mode = runner, chat_id, mode
        self.task: str | None = runner.chat_busy(chat_id)
        self.started_text: str | None = None  # this utterance started self.task early, with these words
        self.interrupting = False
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
        active = self.runner.chat_busy(self.chat_id)
        if active:
            self.task = active
        self.interrupting = self._running()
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
        if self.interrupting or self._running() or len(now) < 3 or not then or now[:len(then)] != then or words in NOISE:
            return  # too short, or whisper is still revising the words it already gave
        self.started_text = text  # whisper has stopped revising the start of the sentence: act on it now
        self._start(text + STILL_SPEAKING)
        if self._running():
            self.runner.expect(self.task, 2.5)

    def on_pause(self, text: str) -> None:
        """A short silence: "stop" acts now, anything else counts as words so far."""
        if _norm(clean(text).text if text.strip() else "") in STOP_WORDS:
            if self._running():
                self.runner.cancel(self.task, "stopped by voice")
                self._event("stopped", text)
            return
        self.last_partial = text  # the words are complete as far as they go: no second hearing needed
        self.on_partial(text)

    def on_final(self, text: str) -> None:
        raw = text
        text = clean(text).text if text.strip() else ""
        words = _norm(text)
        started, self.started_text, self.last_partial, self.partial = self.started_text, None, "", ""
        interrupted, self.interrupting = self.interrupting, False
        if interrupted and not self._running():
            return
        if words in NOISE:
            if self._running():  # nothing was said after all: let the task go on
                self.runner.hold(self.task, 0)
                if started is not None:
                    self.runner.expect(self.task, 0)
            self._event("noise", raw)
            return
        if words in STOP_WORDS:
            if self.task:
                self.runner.cancel(self.task, "stopped by voice")
            self._event("stopped", text)
            return
        if started is not None:
            if not self._running():
                return  # never restart a task that was interrupted while the user spoke
            self.runner.finish_sentence(self.task, text)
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
        self.level = 0.0  # loudness of the newest block, 0-1, for the notch's bars
        self.closed = threading.Event()
        self.ready = threading.Event()
        if transcriber is not None:
            self.ready.set()
        self.on_error: Callable[[str], None] = lambda message: None
        # Cutting runs apart from transcription, so a new utterance is noticed (and a task held) at once.
        for target, name in ((self._cut, "raven-voice-cut"), (self._transcribe, "raven-voice-stt")):
            threading.Thread(target=target, name=name, daemon=True).start()

    def connect(self, transcriber: Any) -> None:
        self.transcriber = transcriber
        self.ready.set()

    def start_microphone(self, device: int | None = None) -> None:
        import sounddevice

        self.stream = sounddevice.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=800,
                                              device=device, callback=lambda data, *_: self.blocks.put(data[:, 0].copy()),
                                              finished_callback=self._disconnected)
        self.stream.start()

    def feed(self, block: np.ndarray) -> None:
        self.blocks.put(np.asarray(block, dtype=np.float32))

    def _disconnected(self) -> None:
        if not self.closed.is_set():
            self.on_error("Microphone disconnected. Check the default input device and try Listen again.")

    def stop(self) -> None:
        self.closed.set()
        self.ready.set()
        self.blocks.put(None)
        stream, self.stream = self.stream, None
        if stream is not None:
            stream.close()  # closing an active PortAudio stream aborts pending capture

    def _cut(self) -> None:
        while (block := self.blocks.get()) is not None:
            if self.closed.is_set():
                break
            self.level = min(1.0, float(np.sqrt(np.mean(np.square(block)))) * 8) if len(block) else 0.0
            for kind, audio in self.segmenter.feed(block):
                if kind == "start":
                    self.post(self.driver.speech_started)
                else:
                    # Nothing was said since the pause: its words are the final ones, so they are not worked out twice.
                    self.jobs.put(("repeat" if kind == "final" and audio is not None and self.segmenter.paused else kind, audio))
        self.jobs.put(None)

    def _transcribe(self) -> None:
        self.ready.wait()
        text = ""
        while (job := self.jobs.get()) is not None:
            if self.closed.is_set():
                break
            kind, audio = job
            if kind == "partial" and not (self.jobs.empty() and getattr(self.transcriber, "partials", True)):
                continue
            try:
                if kind != "repeat":
                    text = self.transcriber.transcribe_samples(audio, self.hints).text if audio is not None else ""
            except Exception:
                self.on_error("Local transcription failed. Check the speech model and try Listen again.")
                return
            callback = {"partial": self.driver.on_partial, "pause": self.driver.on_pause}.get(kind, self.driver.on_final)
            self.post(lambda text=text, callback=callback: callback(text))

