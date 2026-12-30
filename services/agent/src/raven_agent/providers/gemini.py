"""Gemini adapter (google-genai SDK). Translates neutral requests; owns no OS authority.

Retry, fallback, hang cap and in-flight dedup live in ``resilient.ResilientProvider`` (shared with the
Experiential adapter). The policy, ported from the JP Browser project:

* Transient failures (5xx, network) are retried with exponential backoff (0.8 s, 1.6 s, ...),
  honouring a server ``Retry-After`` header or Gemini ``RetryInfo.retryDelay`` (capped at 30 s).
* Rate limit / quota (429) moves to the next model in the configured fallback pool and the
  switch is sticky for the process, so later requests do not hit the exhausted model again.
  With no fallback left, a 429 is backed off and retried on the same model.
* Each attempt is capped (default 20 s). A model that hangs past it hands the request to the next
  fallback model straight away; with none left it is retried on the same model.
* A model still failing with 5xx after its retries (e.g. 503 "overloaded") hands this request to
  the next fallback model, without making the switch sticky.
* Identical concurrent requests share one network call (in-flight dedup); results are never
  cached, because a chat reply depends on live conversation state.
* Counters (network calls, deduped, retries, 429s, model switches) are exposed for /status.
* Gemma models (same endpoint) take no system instruction, tools or response schema: the system
  prompt is folded into the first user turn.

The whole retry/fallback sequence stays inside ``request.timeout_s``. No model ID is hardcoded:
the primary and fallback models come from configuration.
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from .base import Message, ProviderError, ProviderRequest, ProviderResult, ToolCall
from .resilient import ModelSwitchHook, ResilientProvider, parse_retry_after


FOREIGN_CALL_SIGNATURE = b"skip_thought_signature_validator"


def is_gemma(model: str) -> bool:
    return model.lower().startswith("gemma")


class GeminiProvider(ResilientProvider):
    name = "gemini"
    label = "Gemini"
    model_env = "RAVEN_GEMINI_MODEL"
    simulated = False
    takes_video = True  # D097: only Gemini reads the video clip; other drivers get stills

    def __init__(
        self,
        *,
        model: str | None,
        api_key: str | None,
        client: Any | None = None,
        fallback_models: Sequence[str] = (),
        max_attempts: int = 3,
        base_delay_s: float = 0.8,
        attempt_timeout_s: float = 20.0,
        on_model_switch: ModelSwitchHook | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if not model:
            raise ProviderError("config", "RAVEN_GEMINI_MODEL is not set; configure a Gemini model ID.")
        if client is None and not api_key:
            raise ProviderError(
                "config",
                "No Gemini API key. Set GEMINI_API_KEY or store it with scripts/set-gemini-key.ps1.",
            )
        super().__init__(model=model, fallback_models=fallback_models, max_attempts=max_attempts,
                         base_delay_s=base_delay_s, attempt_timeout_s=attempt_timeout_s,
                         on_model_switch=on_model_switch, sleep=sleep)
        if client is None:
            from google import genai

            client = genai.Client(api_key=api_key)
        self._client = client

    async def _attempt(self, model: str, request: ProviderRequest, timeout_s: float) -> ProviderResult:
        contents, config = self._build(request, model)
        resp = await self._client.aio.models.generate_content(model=model, contents=contents, config=config)
        return _map_response(resp, model)

    def _classify(self, exc: Exception) -> tuple[ProviderError, float | None]:
        from google.genai import errors

        if isinstance(exc, errors.APIError):
            return _map_api_error(exc), _retry_after(exc)
        return ProviderError("unavailable", f"Gemini request failed: {type(exc).__name__}", retryable=True), None

    def _usable(self, model: str, request: ProviderRequest) -> bool:
        # Gemma has no function calling, so it cannot serve a request that offers tools.
        return not (request.tools and is_gemma(model))

    # ---- request mapping -----------------------------------------------------------------

    def _build(self, request: ProviderRequest, model: str) -> tuple[list[Any], Any]:
        from google.genai import types

        gemma = is_gemma(model)
        msgs = [(m.role, m.text) for m in request.messages]
        if gemma and request.system:
            # Gemma has no system channel: prepend the system prompt to the first user turn.
            idx = next((i for i, (r, _) in enumerate(msgs) if r == "user"), None)
            if idx is None:
                msgs.insert(0, ("user", request.system))
            else:
                msgs[idx] = ("user", f"{request.system}\n\n{msgs[idx][1]}")
        if gemma and request.response_schema is not None:
            last = len(msgs) - 1
            msgs[last] = (msgs[last][0], msgs[last][1] + "\n\nReply with ONLY the JSON object.")

        if gemma:
            contents = [
                types.Content(role="model" if role == "assistant" else "user", parts=[types.Part(text=text)])
                for role, text in msgs
            ]
        else:
            contents = []
            previous_role = None
            for message in request.messages:
                content = _content(message, types)
                if message.role == previous_role == "tool":
                    contents[-1].parts.extend(content.parts)
                else:
                    contents.append(content)
                previous_role = message.role
        tools = None
        if request.tools and not gemma:
            tools = [
                types.Tool(
                    function_declarations=[
                        types.FunctionDeclaration(
                            name=t.name, description=t.description, parameters_json_schema=t.parameters
                        )
                        for t in request.tools
                    ]
                )
            ]
        structured = request.response_schema is not None and not gemma
        config = types.GenerateContentConfig(
            system_instruction=None if gemma else request.system,
            max_output_tokens=request.max_output_tokens,
            temperature=request.temperature,
            tools=tools,
            response_mime_type="application/json" if structured else None,
            response_json_schema=request.response_schema if structured else None,
            # The application executes and verifies tools itself; never let the SDK auto-run them.
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        return contents, config


# ---- helpers ---------------------------------------------------------------------------------


def _content(m: Message, types: Any) -> Any:
    if m.role == "tool":
        try:
            payload = json.loads(m.text)
        except ValueError:
            payload = m.text
        response = payload if isinstance(payload, dict) else {"result": payload}
        return types.Content(role="user", parts=[types.Part(
            function_response=types.FunctionResponse(name=m.name or "tool", id=m.call_id, response=response))])
    parts = [types.Part(text=m.text)] if m.text else []
    if m.video:  # Gemini's video pipeline is cheaper and sees motion; the stills are for models without one
        parts.append(types.Part(inline_data=types.Blob(data=base64.b64decode(m.video), mime_type="video/mp4"),
                                video_metadata=types.VideoMetadata(fps=4)))
        if m.images:  # the newest frame at full size: video frames are too coarse to aim a click
            parts.append(types.Part.from_bytes(data=base64.b64decode(m.images[-1]), mime_type="image/jpeg"))
    else:
        parts += [types.Part.from_bytes(data=base64.b64decode(img), mime_type="image/jpeg") for img in m.images]
    if m.role == "assistant":
        # Gemini 3 rejects a function call without a thought signature. Calls another model made (model
        # rotation) have none; Google documents this placeholder for them. Only the first call of a turn
        # carries one, so a turn with any signature is Gemini's own and is left as it is.
        foreign = m.tool_calls and not any(c.thought_signature for c in m.tool_calls)
        parts += [types.Part(function_call=types.FunctionCall(name=c.name, args=c.arguments, id=c.call_id),
                             thought_signature=base64.b64decode(c.thought_signature) if c.thought_signature
                             else (FOREIGN_CALL_SIGNATURE if foreign and i == 0 else None))
                  for i, c in enumerate(m.tool_calls)]
    return types.Content(role="model" if m.role == "assistant" else "user", parts=parts or [types.Part(text="")])


def _retry_after(exc: Any) -> float | None:
    """Server-requested wait: HTTP Retry-After (seconds or date), else Gemini RetryInfo.retryDelay."""
    headers = getattr(getattr(exc, "response", None), "headers", None)
    try:
        hint = parse_retry_after(headers.get("retry-after") if headers is not None else None)
    except Exception:
        hint = None
    if hint is not None:
        return hint
    details = getattr(exc, "details", None)
    err = details.get("error") if isinstance(details, dict) else None
    for d in (err or {}).get("details", []) or []:
        if isinstance(d, dict) and str(d.get("@type", "")).endswith("RetryInfo"):
            m = re.fullmatch(r"\s*([\d.]+)s\s*", str(d.get("retryDelay", "")))
            if m:
                return float(m.group(1))
    return None


def _map_api_error(exc: Any) -> ProviderError:
    code = getattr(exc, "code", None)
    detail = getattr(exc, "message", None) or getattr(exc, "status", None) or ""
    if code in (401, 403):
        return ProviderError("auth", f"Gemini rejected the API key or model access ({code}).")
    if code == 429:
        return ProviderError("rate_limited", "Gemini rate limit or quota reached (429).", retryable=True)
    if code == 404:
        return ProviderError("config", f"Gemini model not found (404). Check RAVEN_GEMINI_MODEL. {detail}".strip())
    if code == 400:
        return ProviderError("malformed", f"Gemini rejected the request (400). {detail}".strip())
    if isinstance(code, int) and code >= 500:
        return ProviderError("unavailable", f"Gemini service error ({code}).", retryable=True)
    return ProviderError("unavailable", f"Gemini error ({code}).", retryable=False)


def _map_response(resp: Any, model: str) -> ProviderResult:
    candidates = getattr(resp, "candidates", None) or []
    if not candidates:
        feedback = getattr(resp, "prompt_feedback", None)
        reason = getattr(feedback, "block_reason", None)
        raise ProviderError("malformed", f"Gemini returned no candidates{f' (blocked: {reason})' if reason else ''}.")

    cand = candidates[0]
    texts: list[str] = []
    calls: list[ToolCall] = []
    parts = getattr(getattr(cand, "content", None), "parts", None) or []
    for part in parts:
        if getattr(part, "thought", None):
            continue
        fc = getattr(part, "function_call", None)
        if fc is not None:
            if not getattr(fc, "name", None):
                raise ProviderError("malformed", "Gemini returned a function call without a name.")
            signature = getattr(part, "thought_signature", None)
            calls.append(ToolCall(name=fc.name, arguments=dict(fc.args or {}), call_id=getattr(fc, "id", None),
                                  thought_signature=base64.b64encode(signature).decode("ascii") if signature else None))
        elif getattr(part, "text", None):
            texts.append(part.text)

    finish = getattr(cand, "finish_reason", None)
    finish_str = getattr(finish, "name", None) or (str(finish) if finish is not None else None)
    if not texts and not calls:
        raise ProviderError("malformed", f"Gemini returned an empty response (finish_reason={finish_str}).")

    usage = getattr(resp, "usage_metadata", None)
    return ProviderResult(
        text="".join(texts),
        provider="gemini",
        model=getattr(resp, "model_version", None) or model,
        simulated=False,
        tool_calls=calls,
        input_tokens=getattr(usage, "prompt_token_count", None),
        output_tokens=getattr(usage, "candidates_token_count", None),
        finish_reason=finish_str,
    )
