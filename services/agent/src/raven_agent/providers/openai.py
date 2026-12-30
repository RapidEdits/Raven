"""OpenAI adapter (Responses API over plain httpx).

GPT-6.1 Terra only offers tool calls on the Responses API
(https://developers.openai.com/api/docs/models/gpt-6.1-terra), so Raven does not use Chat Completions here.

* Stateless: every request carries the whole conversation and ``store`` is false, so OpenAI keeps no response object.
* Terra reads text and pictures, not video: the newest pictures of the screen feed are sent as stills.
* Reasoning tokens count towards ``max_output_tokens``, so a request always leaves room for them.
* The key goes to the configured https address only, and never into a message or a log.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from .base import Message, ProviderError, ProviderRequest, ProviderResult, ToolCall
from .resilient import AttemptFailed, ResilientProvider, parse_retry_after

ROOM_FOR_REASONING = 8192


class OpenAIProvider(ResilientProvider):
    name = "openai"
    label = "OpenAI"
    model_env = "RAVEN_OPENAI_MODEL"
    takes_video = False

    def __init__(self, *, model: str, api_key: str | None, base_url: str = "https://api.openai.com/v1", effort: str = "low",
                 client: httpx.AsyncClient | None = None, max_attempts: int = 3, attempt_timeout_s: float = 45.0,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
        if not api_key:
            raise ProviderError("config", "No OpenAI API key. Add it under Preferences.")
        if not base_url.startswith("https://"):
            raise ProviderError("config", "RAVEN_OPENAI_BASE_URL must be an https:// URL.")
        super().__init__(model=model, max_attempts=max_attempts, attempt_timeout_s=attempt_timeout_s, sleep=sleep)
        self._url = base_url.rstrip("/") + "/responses"
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._effort = effort
        self._client = client or httpx.AsyncClient()

    def build_body(self, request: ProviderRequest, model: str) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": model,
            "input": [item for m in request.messages for item in wire_items(m)],
            "store": False,
            "reasoning": {"effort": self._effort},
            "max_output_tokens": max(request.max_output_tokens, ROOM_FOR_REASONING),
        }
        if request.system:
            body["instructions"] = request.system
        if request.tools:
            # strict is on by default in this API and needs every field required; Raven checks the arguments itself.
            body["tools"] = [{"type": "function", "name": t.name, "description": t.description, "parameters": t.parameters,
                              "strict": False} for t in request.tools]
        if request.response_schema is not None:
            body["text"] = {"format": {"type": "json_schema", "name": "response", "schema": request.response_schema,
                                       "strict": False}}
        return body

    async def _attempt(self, model: str, request: ProviderRequest, timeout_s: float) -> ProviderResult:
        resp = await self._client.post(self._url, headers=self._headers, json=self.build_body(request, model), timeout=timeout_s)
        if resp.status_code >= 400:
            raise AttemptFailed(map_error(resp, model), parse_retry_after(resp.headers.get("retry-after")))
        try:
            data = resp.json()
        except ValueError as exc:
            raise ProviderError("malformed", "OpenAI returned a response that is not JSON.") from exc
        return map_response(data, model)

    def _classify(self, exc: Exception) -> tuple[ProviderError, float | None]:
        if isinstance(exc, httpx.TimeoutException):
            return ProviderError("timeout", f"OpenAI did not respond in time ({type(exc).__name__}).", retryable=True), None
        return super()._classify(exc)


def wire_items(m: Message) -> list[dict[str, Any]]:
    if m.role == "tool":
        return [{"type": "function_call_output", "call_id": m.call_id or "", "output": m.text}]
    if m.role == "assistant":
        said = [{"role": "assistant", "content": m.text}] if m.text else []
        return said + [{"type": "function_call", "call_id": c.call_id or f"call_{i}", "name": c.name,
                        "arguments": json.dumps(c.arguments, separators=(",", ":"))} for i, c in enumerate(m.tool_calls)]
    if m.images:
        return [{"role": "user", "content": [{"type": "input_text", "text": m.text}] + [
            {"type": "input_image", "image_url": f"data:image/jpeg;base64,{img}", "detail": "high"} for img in m.images]}]
    return [{"role": "user", "content": m.text}]


def map_error(resp: httpx.Response, model: str) -> ProviderError:
    try:
        err = resp.json().get("error") or {}
    except (ValueError, AttributeError):
        err = {}
    err = err if isinstance(err, dict) else {}
    status, code, message = resp.status_code, str(err.get("code") or ""), str(err.get("message") or "")[:300]
    if status == 401:  # OpenAI's own text repeats part of the key
        return ProviderError("auth", "OpenAI rejected the API key (401). Replace it under Preferences.")
    if code == "insufficient_quota" or status == 402:
        return ProviderError("rate_limited", "Your OpenAI account has no credit left or reached its spending limit. "
                                             "Add credit on platform.openai.com.")
    if status == 429:
        return ProviderError("rate_limited", f"{model} is at OpenAI's rate limit (429).", retryable=True)
    if status in (403, 404):
        return ProviderError("config", f"This OpenAI key cannot use {model} ({status} {code}).")
    if code == "context_length_exceeded":
        return ProviderError("malformed", f"Conversation is too long for {model}.")
    if status >= 500 or status == 408:
        return ProviderError("unavailable", f"OpenAI service error ({status}).", retryable=True)
    return ProviderError("malformed", f"OpenAI rejected the request ({status} {code}: {message}).")


def map_response(data: Any, model: str) -> ProviderResult:
    if not isinstance(data, dict):
        raise ProviderError("malformed", "OpenAI returned an unexpected response shape.")
    if data.get("status") == "failed":
        code = str((data.get("error") or {}).get("code") or "error")
        raise AttemptFailed(ProviderError("unavailable", f"OpenAI could not finish the answer ({code}).", retryable=True))
    if data.get("status") == "incomplete":
        reason = (data.get("incomplete_details") or {}).get("reason")
        if reason == "max_output_tokens":
            raise ProviderError("output_limit", "OpenAI reached the model output limit.")
        raise ProviderError("malformed", f"OpenAI stopped the answer early ({reason}).")
    texts: list[str] = []
    calls: list[ToolCall] = []
    for item in data.get("output") or []:
        if item.get("type") == "message":
            for part in item.get("content") or []:
                if part.get("type") == "refusal":
                    raise ProviderError("malformed", f"The model refused this request: {str(part.get('refusal'))[:300]}")
                texts.append(part.get("text") or "")
        elif item.get("type") == "function_call":
            try:
                args = json.loads(item.get("arguments") or "{}")
            except ValueError as exc:
                raise ProviderError("malformed", f"Tool call {item.get('name')} has arguments that are not valid JSON.") from exc
            if not item.get("name") or not isinstance(args, dict):
                raise ProviderError("malformed", "OpenAI returned a tool call without a name or arguments.")
            calls.append(ToolCall(name=item["name"], arguments=args, call_id=item.get("call_id")))
    text = "".join(texts)
    if not text.strip() and not calls:
        raise ProviderError("malformed", "OpenAI returned an empty response.")
    usage = data.get("usage") or {}
    return ProviderResult(text=text, provider="openai", model=str(data.get("model") or model), simulated=False, tool_calls=calls,
                          input_tokens=usage.get("input_tokens"), output_tokens=usage.get("output_tokens"),
                          finish_reason=data.get("status"))
