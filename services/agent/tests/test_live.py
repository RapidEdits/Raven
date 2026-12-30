"""Live option (D091): one open connection per PC task, with the normal provider behind it. No network."""

import asyncio
import base64
import json
from types import SimpleNamespace as NS

import pytest

from raven_agent import providers
from raven_agent.config import Settings
from raven_agent.providers.base import Message, ProviderError, ProviderRequest, ToolSchema
from raven_agent.providers.live import LiveProvider

from .conftest import make_client
from .test_agent_loop import ScriptedProvider
from .test_session import eventually

TOOLS = [ToolSchema("desktop_plan", "Do steps.", {"type": "object", "properties": {}})]
PIC = base64.b64encode(b"newest").decode()


def call(name, ident, **args):
    return NS(name=name, id=ident, args=args)


class Session:
    """Answers each turn with the next scripted reply: calls, spoken words, or nothing (the connection ended)."""

    def __init__(self, replies):
        self.replies, self.asked, self.results, self.frames, self.closed = list(replies), [], [], [], False

    async def send_client_content(self, *, turns, turn_complete):
        self.asked.append(turns)

    async def send_tool_response(self, *, function_responses):
        self.results.append(function_responses)

    async def send_realtime_input(self, *, video):
        self.frames.append(video.data)

    async def receive(self):
        reply = self.replies.pop(0) if self.replies else None
        if reply == "hang":
            await asyncio.sleep(60)
        if isinstance(reply, str):
            yield NS(tool_call=None, server_content=NS(output_transcription=NS(text=reply)))
        elif reply:
            yield NS(tool_call=NS(function_calls=reply), server_content=None,
                     usage_metadata=NS(prompt_token_count=7, response_token_count=3))


class Connect:
    def __init__(self, *sessions):
        self.sessions, self.configs = list(sessions), []

    def __call__(self, config):
        self.configs.append(config)
        session = self.sessions.pop(0)

        class Open:
            async def __aenter__(self):
                if isinstance(session, Exception):
                    raise session
                return session

            async def __aexit__(self, *_):
                session.closed = True

        return Open()


def request(*messages, tools=TOOLS):
    return ProviderRequest("system", list(messages), tools=tools)


def live(connect, base=None, **kw):
    return LiveProvider(base or ScriptedProvider(["from base"]), model="live-1", connect=connect, **kw)


def after(result, *more, status="succeeded"):
    """The conversation as the task loop writes it after a reply."""
    out = [Message("assistant", result.text, tool_calls=tuple(result.tool_calls))]
    out += [Message("tool", json.dumps({"status": status}), call_id=c.call_id, name=c.name) for c in result.tool_calls]
    return [*out, *more]


async def test_steps_share_one_connection_and_the_picture_rides_in_the_result():
    session = Session([[call("desktop_plan", "a", steps=[1])], [call("task_done", "b", answer="Opened it.")]])
    connect = Connect(session)
    p = live(connect)
    goal = Message("user", "Open it")
    first = await p.generate(request(goal, Message("user", "[Raven screen] now", images=("b2xk", PIC))))
    assert (first.tool_calls[0].call_id, first.tool_calls[0].arguments, first.model) == ("a", {"steps": [1]}, "live-1")
    assert (first.input_tokens, first.output_tokens) == (7, 3)
    assert session.asked[0].parts[0].inline_data.data == b"newest" and "Open it" in session.asked[0].parts[1].text
    second = await p.generate(request(goal, *after(first), Message("user", "[Raven screen] later", images=(PIC,))))
    assert second.text == "Opened it." and not second.tool_calls
    answer = session.results[0][0]
    assert answer.id == "a" and answer.response == {"status": "succeeded", "raven": "[Raven screen] later"}
    assert answer.parts[0].inline_data.data == b"newest"
    assert len(connect.configs) == 1 and len(session.asked) == 1  # nothing was sent twice
    await p.close()
    assert session.closed


async def test_an_answer_raven_doubts_continues_on_the_same_connection():
    session = Session([[call("desktop_task_done", "a", answer="Done")], [call("desktop_plan", "b")]])
    p = live(Connect(session))
    first = await p.generate(request(Message("user", "x")))
    again = await p.generate(request(Message("user", "x"), Message("assistant", first.text), Message("user", "Not proven.")))
    assert again.tool_calls[0].call_id == "b"
    assert (session.results[0][0].id, session.results[0][0].name) == ("a", "desktop_task_done")
    assert session.results[0][0].response == {"not_finished": "Not proven."}


async def test_an_early_answer_beside_a_step_is_refused():
    session = Session([[call("desktop_plan", "a"), call("task_done", "b", answer="Done")]])
    result = await live(Connect(session)).generate(request(Message("user", "x")))
    assert [c.name for c in result.tool_calls] == ["desktop_plan"] and session.results[0][0].id == "b"


async def test_a_spoken_answer_is_the_answer_and_the_talk_can_go_on():
    session = Session(["It says 912.", [call("desktop_plan", "b")]])
    p = live(Connect(session))
    first = await p.generate(request(Message("user", "x")))
    assert first.text == "It says 912." and not first.tool_calls and p.faults == 0
    again = await p.generate(request(Message("user", "x"), Message("assistant", first.text), Message("user", "Not proven.")))
    assert again.tool_calls[0].call_id == "b" and session.asked[1].parts[-1].text == "Not proven."


@pytest.mark.parametrize("reply", [None, "hang"])
async def test_a_fault_hands_the_same_step_to_the_normal_provider(monkeypatch, reply):
    monkeypatch.setattr("raven_agent.providers.live.REPLY_S", 0.05)
    first, second = Session([reply]), Session([reply])
    base, notes = ScriptedProvider(["from base"]), []
    p = live(Connect(first, second), base, on_step=notes.append)
    req = request(Message("user", "x"))
    for _ in range(3):
        assert (await p.generate(req)).text == "from base"
    assert base.requests == [req, req, req] and first.closed and second.closed
    assert len(notes) == 2 and p.faults == 2  # the third step did not try to connect again


async def test_no_connection_falls_back_and_a_later_one_gets_the_history():
    session = Session([[call("desktop_plan", "z")]])
    base = ScriptedProvider([[("desktop_plan", {"steps": ["one"]})]])
    p = live(Connect(OSError("offline"), session), base)
    first = await p.generate(request(Message("user", "x")))
    done = [Message("assistant", "", tool_calls=tuple(first.tool_calls)),
            Message("tool", '{"status":"succeeded"}', call_id="call_1", name="desktop_plan"), Message("user", "[Raven screen] now")]
    result = await p.generate(request(Message("user", "x"), *done))
    told = session.asked[0].parts[-1].text
    assert result.tool_calls[0].call_id == "z"
    assert told.index("[you called desktop_plan]") < told.index("[result of desktop_plan]") < told.index("[Raven screen] now")


async def test_the_closing_summary_and_errors_of_the_normal_provider_pass_through():
    class Broken:
        name, model, simulated = "b", "b-1", False

        async def generate(self, _):
            raise ProviderError("auth", "Bad key")

    connect = Connect()
    with pytest.raises(ProviderError):
        await live(connect, Broken()).generate(request(Message("user", "x"), tools=[]))
    assert connect.configs == []


async def test_a_warm_connection_is_used_once_and_closed_if_never_used():
    session, spare = Session([[call("desktop_plan", "a")]]), Session([])
    connect = Connect(session, spare)
    p = live(connect)
    p.warm(request())
    await p.generate(request(Message("user", "answer now without tools")))
    assert len(connect.configs) == 1 and session.asked[0].parts[-1].text == "call task_done now"
    unused = live(connect)
    unused.warm(request())
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    await unused.close()
    assert spare.closed
    broken = live(Connect(OSError("offline"), OSError("offline")))
    broken.warm(request())
    assert (await broken.generate(request(Message("user", "x")))).text == "from base" and broken.faults == 1


async def test_a_pause_closes_the_connection():
    session = Session(["hang"])
    p = live(Connect(session))
    job = asyncio.create_task(p.generate(request(Message("user", "x"))))
    await asyncio.sleep(0.02)
    job.cancel()
    await asyncio.gather(job, return_exceptions=True)
    assert session.closed and p.session is None and p.faults == 0


async def test_the_stream_sends_only_changed_frames(monkeypatch):
    monkeypatch.setattr("raven_agent.providers.live.FRAME_S", 0.01)
    session, shown = Session([[call("desktop_plan", "a")]]), [b"one"]
    p = live(Connect(session), frame=lambda: shown[0])
    await p.generate(request(Message("user", "x")))
    await asyncio.sleep(0.12)
    shown[0] = b"two"
    await asyncio.sleep(0.12)
    await p.close()
    assert session.frames == [b"one", b"two"]


@pytest.mark.parametrize("on", [True, False])
def test_the_switch_decides_and_the_connection_is_closed_with_the_task(tmp_path, monkeypatch, on):
    session, connect_calls, windows = Session([[call("desktop_key", "a", keys="ESC")], [call("task_done", "b", answer="Pressed it.")]]), [], []

    class Window:
        def __init__(self, model):
            self.feed = NS(latest=lambda: None)
            windows.append(self)

        def watch(self, *_):
            return lambda: None

        def execute(self, name, args):
            return {"status": "succeeded"}

    def connector(model, key):
        connect_calls.append(model)
        return Connect(session)

    monkeypatch.setattr("raven_agent.tasks.DesktopSession", Window)
    monkeypatch.setattr(providers, "load_gemini_api_key", lambda: "test")
    monkeypatch.setattr("raven_agent.providers.live.connector", connector)
    base = ScriptedProvider(["Step by step."])
    with make_client(Settings(data_dir=tmp_path, desktop_control=True, screen_vision=True), base) as client:
        prefs = client.get("/status").json()["preferences"]
        assert prefs["live"] is True  # D095
        client.post("/settings/agent", json={**prefs, "live": on})
        chat = client.post("/chats", json={}).json()["id"]
        client.post(f"/chats/{chat}/messages", json={"text": "Press Escape", "mode": "desktop"})
        eventually(lambda: not client.app.state.runner.active)
        assert client.get("/overview").json()["last"]["text"] == ("Pressed it." if on else "Step by step.")
    assert connect_calls == (["gemini-4-live"] if on else []) and session.closed is on
    assert getattr(windows[0], "live", False) is on


def test_without_a_gemini_key_live_is_the_normal_provider(monkeypatch):
    monkeypatch.setattr(providers, "load_gemini_api_key", lambda: None)
    base = ScriptedProvider(["x"])
    assert providers.build_live(Settings(data_dir="x"), base, lambda: None, print) is base


def test_a_free_model_that_sees_drives_pc_tasks_instead_of_live(monkeypatch):
    monkeypatch.setattr(providers, "load_gemini_api_key", lambda: "test")
    monkeypatch.setattr(providers, "load_openrouter_api_key", lambda: "sk-or-v1-" + "x" * 40)
    base = ScriptedProvider(["x"])
    assert providers.build_live(Settings(data_dir="x"), base, lambda: None, print) is base
