"""Skydive S6: streaming voice drives and steers tasks. See docs/skydive-goal.md."""

import json
import time

import numpy as np

from raven_agent.config import Settings
from raven_agent.voice.live import STILL_SPEAKING, Segmenter, VoiceDriver

from .conftest import make_client
from .test_agent_loop import ScriptedProvider

RATE = 16000


def _blocks(*parts):
    """(seconds, amplitude) parts -> 50 ms blocks of noise or a tone."""
    rng = np.random.default_rng(1)
    for seconds, amp in parts:
        n = int(seconds * RATE)
        t = np.arange(n) / RATE
        audio = amp * np.sin(2 * np.pi * 220 * t) if amp > 0.01 else rng.normal(0, 0.001, n)
        for i in range(0, n, 800):
            yield audio[i:i + 800].astype(np.float32)


def test_segmenter_cuts_one_utterance_with_partials_while_speaking():
    seg = Segmenter()
    events = [(kind, audio) for block in _blocks((0.6, 0), (1.6, 0.1), (1.6, 0)) for kind, audio in seg.feed(block)]
    kinds = [k for k, _ in events]
    assert kinds[0] == "start" and kinds[-1] == "final" and kinds.count("final") == 1
    assert 1 <= kinds.count("partial") <= 3  # every 0.6 s once 0.5 s is voiced
    final = events[-1][1]
    assert 2.8 <= len(final) / RATE <= 3.4  # preroll + speech + the closing pause
    seg = Segmenter()
    assert [k for b in _blocks((0.5, 0), (0.15, 0.1), (1.6, 0)) for k, a in seg.feed(b) if k == "final"] == ["final"]
    assert seg.audio == []  # a click is cut off and dropped (final carries no audio)


def test_a_breath_inside_a_request_does_not_cut_it():
    seg = Segmenter()
    events = [e for b in _blocks((0.5, 0), (1.0, 0.1), (0.9, 0), (0.8, 0.1), (1.6, 0)) for e in seg.feed(b)]
    kinds = [k for k, _ in events]
    assert kinds.count("start") == kinds.count("final") == 1 and kinds.count("pause") == 2
    assert kinds[-2:] == ["pause", "final"]  # silence is not transcribed again and again


def test_stop_acts_at_the_pause_and_a_finished_phrase_starts_there():
    runner = FakeRunner()
    voice = VoiceDriver(runner, "c1")
    voice.on_pause("Open Notepad now.")
    assert runner.calls[0] == ("start", "Open Notepad now." + STILL_SPEAKING)
    voice.on_final("Open Notepad now.")
    voice.speech_started()
    voice.on_pause("Stop.")
    assert runner.calls[-1] == ("cancel", "stopped by voice")
    runner.active.clear()
    voice.on_final("Stop.")
    assert runner.calls[-1] == ("cancel", "stopped by voice")  # and nothing new starts


def test_words_heard_at_the_pause_are_not_transcribed_twice():
    from raven_agent.voice.live import Listener

    heard, finals = [], []

    class Ears:
        def transcribe_samples(self, audio, hints):
            heard.append(len(audio))
            return type("T", (), {"text": f"words {len(heard)}"})

    driver = type("D", (), {"speech_started": lambda s: None, "on_partial": lambda s, t: None, "on_pause": lambda s, t: None,
                            "on_final": lambda s, t: finals.append(t)})()
    ears = Listener(Ears(), driver, lambda callback: callback())
    for block in _blocks((0.3, 0), (0.4, 0.1), (1.6, 0)):
        ears.feed(block)
    end = time.monotonic() + 3
    while not finals and time.monotonic() < end:
        time.sleep(0.01)
    ears.stop()
    assert finals == ["words 1"] and len(heard) == 1


class FakeRunner:
    def __init__(self):
        self.active, self.calls = {}, []

    def chat_busy(self, chat_id):
        return next(iter(self.active), None)

    def finish_sentence(self, task, text):
        pass

    def start(self, chat_id, text, mode):
        self.calls.append(("start", text))
        self.active["t1"] = True
        return "t1"

    def __getattr__(self, name):  # steer, hold, expect, cancel
        return lambda task, *args, **kw: self.calls.append((name, *args, *kw.values()))


def test_a_task_starts_on_a_stable_partial_before_the_sentence_ends():
    runner = FakeRunner()
    voice = VoiceDriver(runner, "c1")
    voice.speech_started()
    voice.on_partial("Open")
    voice.on_partial("Open Notepad and")  # three words, and the start was not revised
    assert runner.calls == [("start", "Open Notepad and" + STILL_SPEAKING), ("expect", 2.5)]
    voice.on_partial("Open Notepad and type hello")
    assert runner.calls[-1] == ("expect", 2.5)  # still speaking: the task may not finish yet
    voice.on_final("Open Notepad and type hello.")
    assert runner.calls[-1] == ("steer", "The user finished the sentence: Open Notepad and type hello.", False)


def test_unstable_or_short_partials_wait_for_the_final():
    runner = FakeRunner()
    voice = VoiceDriver(runner, "c1")
    voice.on_partial("Open note")
    voice.on_partial("Open Notepad please")  # revised ("note" became "Notepad"): wait
    voice.on_final("Open Notepad please")
    assert runner.calls == [("start", "Open Notepad please")]


def test_speech_during_a_task_holds_it_and_the_words_redirect_or_stop_it():
    runner = FakeRunner()
    voice = VoiceDriver(runner, "c1")
    voice.on_final("Click the blue button")
    voice.speech_started()
    assert runner.calls[-1] == ("hold",)
    voice.on_partial("no the other")  # partials of a correction never start or steer anything
    voice.on_final("No, the other one.")
    assert runner.calls[-1] == ("steer", "No, the other one.", True)
    voice.on_final("Thank you.")  # whisper's usual output for noise: release the hold, say nothing
    assert runner.calls[-1] == ("hold", 0)
    voice.on_final("Stop!")
    assert runner.calls[-1] == ("cancel", "stopped by voice")


def test_a_revised_sentence_start_redirects_the_early_task():
    runner = FakeRunner()
    voice = VoiceDriver(runner, "c1")
    voice.on_partial("Open the")
    voice.on_partial("Open the file menu")
    voice.on_final("Open the Edit menu")
    assert runner.calls[-1] == ("steer", "The user finished the sentence: Open the Edit menu", True)


def _desktop_client(tmp_path, monkeypatch, model, during):
    """A desktop task whose first action runs ``during(runner)``, as if the user spoke while Raven acted."""
    holder = {}
    ran = []

    class Session:
        def __init__(self, model):
            pass

        def execute(self, name, args):
            ran.append(args.get("keys"))
            if len(ran) == 1:
                during(holder["runner"])
            return {"status": "succeeded"}

    monkeypatch.setattr("raven_agent.tasks.DesktopSession", Session)
    client = make_client(Settings(data_dir=tmp_path, desktop_control=True), model)
    holder["runner"] = client.app.state.runner
    return client, ran


def test_words_spoken_during_a_task_skip_the_rest_of_the_reply_and_reach_the_model(tmp_path, monkeypatch):
    model = ScriptedProvider([[("desktop_key", {"keys": "A"}), ("desktop_key", {"keys": "B"})], "Re-planned."])
    steer = lambda runner: runner.steer(next(iter(runner.active)), "No, the other one.", redirect=True)
    client, ran = _desktop_client(tmp_path, monkeypatch, model, steer)
    with client:
        chat = client.post("/chats", json={}).json()["id"]
        task = client.post(f"/chats/{chat}/messages", json={"text": "Press A then B.", "mode": "desktop"}).json()
        assert client.get(f"/tasks/{task['task_id']}").json()["status"] == "completed"
    assert ran == ["A"]  # B was planned before the correction
    last = model.requests[-1].messages
    results = [json.loads(m.text) for m in last if m.role == "tool"]
    assert results[-1]["error"]["code"] == "user_spoke"
    assert last[-1].role == "user" and "No, the other one." in last[-1].text


def test_an_early_task_does_not_finish_before_the_sentence_ends(tmp_path, monkeypatch):
    import threading

    model = ScriptedProvider([[("desktop_key", {"keys": "A"})], "Done with the first part.", "Typed hello too."])

    def later(runner):
        task = next(iter(runner.active))
        runner.expect(task, 3.0)  # the user is still talking
        threading.Timer(0.4, lambda: runner.steer(task, "The user finished the sentence: ...and type hello",
                                                  redirect=False)).start()

    client, ran = _desktop_client(tmp_path, monkeypatch, model, later)
    started = time.monotonic()
    with client:
        chat = client.post("/chats", json={}).json()["id"]
        client.post(f"/chats/{chat}/messages", json={"text": "Press A", "mode": "desktop"})
    assert time.monotonic() - started < 3.0  # finished when the words came, not at the deadline
    assert len(model.requests) == 3 and "type hello" in model.requests[-1].messages[-1].text


def test_words_are_not_typed_before_the_sentence_is_finished(tmp_path, monkeypatch):
    import threading

    model = ScriptedProvider([[("desktop_key", {"keys": "A"})], [("desktop_type", {"text": "good morn"})],
                              "Waiting.", [("desktop_type", {"text": "good morning everyone"})], "Typed."])
    typed = []

    def later(runner):
        task = next(iter(runner.active))
        runner.expect(task, 3.0)
        threading.Timer(0.5, lambda: runner.steer(task, "The user finished the sentence: type good morning everyone",
                                                  redirect=False)).start()

    client, ran = _desktop_client(tmp_path, monkeypatch, model, later)
    with client:
        chat = client.post("/chats", json={}).json()["id"]
        client.post(f"/chats/{chat}/messages", json={"text": "type good morn", "mode": "desktop"})
    results = [json.loads(m.text) for m in model.requests[2].messages if m.role == "tool"]
    assert results[-1]["error"]["code"] == "user_speaking"
    assert [r for r in ran if r is None] == [None]  # only the full sentence was typed (desktop_type has no keys)


def test_the_end_of_one_sentence_does_not_lift_the_hold_of_the_next():
    from raven_agent.agent import TaskControl
    control = TaskControl()
    control.expect(2.5)
    control.hold()  # a new utterance began
    control.steer("The user finished the sentence: type good morning", redirect=False)
    assert control.interrupted and control.expect_until == 0.0
    control.steer("No, type good evening instead.", redirect=True)
    assert control.hold_until == 0.0 and control.redirect
