"""Live option (D091): one open Gemini Live connection per PC task, in place of a new request per step.

The task loop does not change. It still asks for the next step with ``generate`` and still runs, checks and records every
tool call itself; only the way the model is reached differs:

* The screen is streamed for as long as the task runs, at most one frame a second (Google's limit), and only when it
  changed. Frames come from Raven's own feed, so private windows are already black.
* A step sends only what is new. The newest picture travels inside the results of the last calls: sent beside them, even a
  second earlier, the models clicked blind (measured 2026-12-26: 0-3 of 8 right, against 7 of 8 inside).
* The live models speak instead of writing. The final answer comes through the ``task_done`` tool, or, when the model
  says it aloud anyway, from the transcript. As with any model, a reply without a step is a final answer.
* Any fault (no connection, silence, a limit) hands the same step to the normal provider, which gets the whole request.
  After ``MAX_FAULTS`` the rest of the task stays there.
* With a free OpenRouter model that sees the screen set up, PC tasks skip Live: that model drives them instead (D097).
  The GLM planner was removed the same day: it showed no time gain (T-LIVE-03) and used free requests.

One object serves one task: ``close`` ends the stream.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import statistics
import time
from collections.abc import Callable
from typing import Any

from .base import Message, ModelProvider, ProviderError, ProviderRequest, ProviderResult, ToolCall, ToolSchema

log = logging.getLogger("raven.live")
FRAME_S = 1.0
CONNECT_S = 6.0
REPLY_S = 8.0
MAX_FAULTS = 2
SAID = ("said",)
DONE = ToolSchema("task_done", "End the task and give the user your final answer, in plain words. Use it when the request is "
                  "done, or cannot be done, or needs the user.",
                  {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]})
RULES = ("\nYou are connected live: the newest picture is the screen now, and older ones are history. The user is deaf, so spoken "
         "words are lost. Reply to every turn with a tool call: the next step, or task_done with the final answer in one or two "
         "short sentences. Report what the screen shows, even when it is not what you expected.")


class LiveProvider:
    simulated = False

    def __init__(self, base: ModelProvider, *, model: str, connect: Callable[[Any], Any],
                 frame: Callable[[], bytes | None] | None = None,
                 on_step: Callable[[str], None] | None = None) -> None:
        self.base, self.live_model, self._connect, self._frame = base, model, connect, frame
        self.note = on_step or (lambda text: None)
        self.name, self.model = base.name, base.model
        self.faults = 0
        self.session: Any = None
        self._open: Any = None
        self._stream: asyncio.Task | None = None
        self._opening: asyncio.Task | None = None
        self._last: tuple[str, ...] | None = None  # what the model asked for last: call IDs, or the answer's own call
        self._tools: tuple[str, ...] = ()
        self.times: list[float] = []

    @property
    def takes_video(self) -> bool:
        return bool(getattr(self.base, "takes_video", True))

    def warm(self, request: ProviderRequest) -> None:
        """Connect while Raven takes the first picture. A failure shows up in the first step, which handles it."""
        self._opening = asyncio.create_task(self._begin(request))

    # ---- the provider interface ----------------------------------------------------------------------------

    async def generate(self, request: ProviderRequest) -> ProviderResult:
        # A step without tools is the closing summary; structured output is not the live models' job either.
        if self.faults < MAX_FAULTS and request.tools and request.response_schema is None:
            started = time.monotonic()
            try:
                result = await self._step(request)
                self.times.append(time.monotonic() - started)
                self.name, self.model = "gemini", self.live_model
                return result
            except asyncio.CancelledError:
                await self._drop()
                raise
            except Exception as exc:
                self.faults += 1
                log.warning("live step failed (%s): %s", type(exc).__name__, str(exc)[:200])
                self.note("live connection failed; continuing step by step" + ("" if self.faults >= MAX_FAULTS else ", will reconnect"))
                await self._drop()
        self.name, self.model = self.base.name, self.base.model
        return await self.base.generate(request)

    async def close(self) -> None:
        await self._drop()
        if self.times:
            log.info("live: %d steps, median %.2f s, %d faults", len(self.times), statistics.median(self.times), self.faults)

    # ---- one step --------------------------------------------------------------------------------------------

    async def _step(self, request: ProviderRequest) -> ProviderResult:
        tools = tuple(t.name for t in request.tools)
        if self._opening:
            opening, self._opening = self._opening, None
            await asyncio.wait_for(opening, CONNECT_S)
        fresh = None
        if self.session and tools == self._tools:
            fresh = _since(request.messages, self._last) if self._last else list(request.messages)
        if fresh is None:
            await self._drop()
            await asyncio.wait_for(self._begin(request), CONNECT_S)
            fresh = list(request.messages)
        picture = next((m.images[-1] for m in reversed(fresh) if m.images), None)
        jpeg = base64.b64decode(picture) if picture else None
        # Said to other models, this makes a live one speak its answer, which takes 4 to 5 s instead of under 1 s.
        words = [m.text.replace("answer now without tools", "call task_done now") for m in fresh if m.role == "user" and m.text]
        if self._last is None:
            await self._ask("\n\n".join(_told(request.messages, words)), jpeg)
        elif self._last == SAID:
            await self._ask("\n\n".join(words), jpeg)
        elif self._last[0].startswith("done:"):
            await self._reply([(self._last[0][5:], self._done, {"not_finished": "\n\n".join(words)})], jpeg)
        else:
            results = [(m.call_id, m.name, _result(m)) for m in fresh if m.role == "tool"]
            if set(self._last) - {ident for ident, _, _ in results}:
                raise RuntimeError("a call has no result")
            if words:  # everything the model needs is in one message, because it answers as soon as it has the results
                results[-1][2]["raven"] = "\n\n".join(words)
            await self._reply(results, jpeg)
        return await asyncio.wait_for(self._receive(), request.timeout_s)

    async def _receive(self) -> ProviderResult:
        used = [0, 0]
        said: list[str] = []
        clock = asyncio.get_running_loop().time
        async with asyncio.timeout(REPLY_S) as limit:  # of silence: a long spoken answer may take longer
            while True:
                got = False
                async for message in self.session.receive():
                    got = True
                    if usage := getattr(message, "usage_metadata", None):
                        used = [usage.prompt_token_count or used[0], usage.response_token_count or used[1]]
                    content = getattr(message, "server_content", None)
                    if content and content.output_transcription and content.output_transcription.text:
                        said.append(content.output_transcription.text)
                        limit.reschedule(clock() + REPLY_S)
                    if message.tool_call and message.tool_call.function_calls:
                        calls = message.tool_call.function_calls
                        finish = [c for c in calls if c.name.endswith(DONE.name)]  # also seen: desktop_task_done
                        base = dict(provider="gemini", model=self.live_model, simulated=False, input_tokens=used[0], output_tokens=used[1])
                        work = [c for c in calls if c not in finish]
                        if not work:
                            self._last = (f"done:{calls[0].id}",)
                            self._done = calls[0].name
                            return ProviderResult(text=str((calls[0].args or {}).get("answer") or "Done."), **base)
                        if len(work) < len(calls):  # an answer beside unfinished steps is too early: only the steps count
                            await self._reply([(c.id, c.name, {"error": "Not yet: first see the result of your other call."})
                                               for c in finish])
                        self._last = tuple(c.id for c in work)
                        return ProviderResult(text="", tool_calls=[ToolCall(c.name, dict(c.args or {}), c.id) for c in work], **base)
                if text := "".join(said).strip():
                    self._last = SAID
                    return ProviderResult(text=text, provider="gemini", model=self.live_model, simulated=False,
                                          input_tokens=used[0], output_tokens=used[1])
                if not got:
                    raise RuntimeError("the live connection ended")

    async def _show(self, jpeg: bytes | None) -> None:
        if jpeg:
            from google.genai import types

            await self.session.send_realtime_input(video=types.Blob(data=jpeg, mime_type="image/jpeg"))
            self._shown = time.monotonic()

    async def _ask(self, text: str, jpeg: bytes | None) -> None:
        from google.genai import types

        parts = [types.Part.from_bytes(data=jpeg, mime_type="image/jpeg")] if jpeg else []
        await self.session.send_client_content(
            turns=types.Content(role="user", parts=[*parts, types.Part(text=text)]), turn_complete=True)

    async def _reply(self, results: list[tuple[str, str, dict]], jpeg: bytes | None = None) -> None:
        from google.genai import types

        picture = [types.FunctionResponsePart(inline_data=types.FunctionResponseBlob(data=jpeg, mime_type="image/jpeg"))] if jpeg else None
        await self.session.send_tool_response(function_responses=[
            types.FunctionResponse(id=i, name=n, response=r, parts=picture if k == len(results) else None)
            for k, (i, n, r) in enumerate(results, 1)])

    # ---- connection and stream -----------------------------------------------------------------------------------

    async def _begin(self, request: ProviderRequest) -> None:
        self._open = self._connect(live_config(request))
        self.session = await self._open.__aenter__()
        self._last = None
        self._tools = tuple(t.name for t in request.tools)
        self._shown = 0.0
        if self._frame:
            self._stream = asyncio.create_task(self._watch(self.session))

    async def _watch(self, session: Any) -> None:
        """Keep the model's view current between steps."""
        previous = None
        try:
            while True:
                await asyncio.sleep(FRAME_S)
                if time.monotonic() - self._shown < FRAME_S:
                    continue
                jpeg = await asyncio.to_thread(self._frame)
                if jpeg and jpeg != previous and session is self.session:
                    previous = jpeg
                    await self._show(jpeg)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # the next step notices a dead connection itself
            log.info("live stream ended: %s", type(exc).__name__)

    async def _drop(self) -> None:
        opening, self._opening = self._opening, None
        if opening:
            opening.cancel()
            await asyncio.gather(opening, return_exceptions=True)
        stream, self._stream = self._stream, None
        opened, self._open, self.session, self._last = self._open, None, None, None
        if stream:
            stream.cancel()
        if opened:
            try:
                await asyncio.wait_for(opened.__aexit__(None, None, None), 2)
            except Exception:
                pass


def _since(messages: list[Message], last: tuple[str, ...] | None) -> list[Message] | None:
    """The messages after the model's last reply, or None when that reply is not in this conversation."""
    if not last:
        return None
    for i in range(len(messages) - 1, -1, -1):
        m = messages[i]
        if m.role == "assistant":
            ours = (last == SAID or last[0].startswith("done:")) and not m.tool_calls or tuple(c.call_id for c in m.tool_calls) == last
            return messages[i + 1:] if ours else None
    return None


def _told(messages: list[Message], words: list[str]) -> list[str]:
    """A conversation as text, for a new connection: live sessions take no model or tool turns from before."""
    if all(m.role == "user" for m in messages):
        return words
    lines = []
    for m in messages:
        if m.role == "tool":
            lines.append(f"[result of {m.name}] {m.text[:6000]}")
        elif m.role == "assistant":
            lines += [f"[you called {c.name}] {json.dumps(c.arguments, ensure_ascii=False)[:1500]}" for c in m.tool_calls]
            lines += [f"[you said] {m.text}"] if m.text else []
        elif m.text:
            lines.append(m.text)
    return [*lines, *words[len([m for m in messages if m.role == "user" and m.text]):]]


def _result(m: Message) -> dict[str, Any]:
    try:
        value = json.loads(m.text)
    except ValueError:
        value = m.text
    return dict(value) if isinstance(value, dict) else {"result": value}


def live_config(request: ProviderRequest) -> Any:
    from google.genai import types

    return types.LiveConnectConfig(
        response_modalities=["AUDIO"], output_audio_transcription=types.AudioTranscriptionConfig(),
        media_resolution="MEDIA_RESOLUTION_HIGH", temperature=request.temperature,
        system_instruction=request.system + RULES,
        context_window_compression=types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()),
        tools=[types.Tool(function_declarations=[types.FunctionDeclaration(
            name=t.name, description=t.description, parameters_json_schema=t.parameters, behavior="BLOCKING")
            for t in (*request.tools, DONE)])])


def connector(model: str, api_key: str) -> Callable[[Any], Any]:
    """google-genai's default live address answers 404 for these models; v1beta is the documented one."""
    from google import genai

    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
    return lambda config: client.aio.live.connect(model=model, config=config)
