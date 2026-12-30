"""Experiential Labs gateway adapter (OpenAI Chat Completions over plain httpx).

Docs: https://docs.experientiallabs.ai/docs (chat-completions, errors, model-selection, tool-calling).

* POST {base}/chat/completions, ``Authorization: Bearer <xpl_ key>``. Base URL defaults to
  https://api.experientiallabs.ai/v1 and must be https (the key never travels in clear text).
* Raven owns retries (``ResilientProvider``). The gateway still fails over between the provider routes
  of one model before any output, but is capped so the two retry layers do not multiply:
  ``gateway.retry = {max_attempts_per_route: 1, max_total_attempts: 3}``.
* One ``Idempotency-Key`` per logical request and model, so an ambiguous retry is replayed, not billed
  twice (the gateway's delivery is at least once).
* Errors are classified by ``error.code`` (never by message text), following the gateway's retry table:
  retry 429 rate_limit_exceeded / admission_capacity_exceeded / unavailable_route / gateway_overloaded
  and 5xx (honouring Retry-After); never retry 400/401/402/403/409 or 429 insufficient_quota.
* A 200 with ``x-gateway-warning: empty_completion`` is a non-retryable empty answer.
* No model ID is hardcoded; ``RAVEN_EXPERIENTIAL_MODEL`` is required.
"""

from __future__ import annotations

import asyncio
import contextvars
import hashlib
import json
import uuid
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

import httpx

from .base import Message, ProviderError, ProviderRequest, ProviderResult, ToolCall
from .resilient import AttemptFailed, ModelSwitchHook, ResilientProvider, parse_retry_after

DEFAULT_BASE_URL = "https://api.experientiallabs.ai/v1"
GATEWAY_RETRY = {"retry": {"max_attempts_per_route": 1, "max_total_attempts": 3}, "routing": {"allow_fallbacks": True}}

# One logical operation per generate(); each asyncio task has its own copy, so concurrent requests never share it.
_operation: contextvars.ContextVar[str] = contextvars.ContextVar("raven_experiential_operation", default="")

RETRYABLE_429 = {"rate_limit_exceeded", "admission_capacity_exceeded", "unavailable_route", "gateway_overloaded",
                 "free_limit_reached"}


class ExperientialProvider(ResilientProvider):
    name = "experiential"
    label = "Experiential"
    model_env = "RAVEN_EXPERIENTIAL_MODEL"
    simulated = False
    takes_video = False  # the wire format sends pictures only (D097)

    def __init__(
        self,
        *,
        model: str | None,
        api_key: str | None,
        base_url: str = DEFAULT_BASE_URL,
        client: httpx.AsyncClient | None = None,
        fallback_models: Sequence[str] = (),
        max_attempts: int = 3,
        base_delay_s: float = 0.8,
        attempt_timeout_s: float = 20.0,
        on_model_switch: ModelSwitchHook | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if not model:
            raise ProviderError("config", "RAVEN_EXPERIENTIAL_MODEL is not set; configure a model slug (e.g. from GET /v1/models).")
        if not api_key:
            raise ProviderError(
                "config",
                "No Experiential API key. Set EXPERIENTIAL_API_KEY or store it with scripts/set-experiential-key.ps1.",
            )
        if not base_url.startswith("https://"):
            raise ProviderError("config", "RAVEN_EXPERIENTIAL_BASE_URL must be an https:// URL.")
        super().__init__(model=model, fallback_models=fallback_models, max_attempts=max_attempts,
                         base_delay_s=base_delay_s, attempt_timeout_s=attempt_timeout_s,
                         on_model_switch=on_model_switch, sleep=sleep)
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        self._client = client or httpx.AsyncClient()

    async def _generate(self, request: ProviderRequest) -> ProviderResult:
        _operation.set(uuid.uuid4().hex)  # shared by every retry of this request, private to this task
        return await super()._generate(request)

    def _idempotency_key(self, model: str) -> str:
        # Same body => same key on a retry; a different model is a different body, so a different key.
        return f"raven-{_operation.get() or uuid.uuid4().hex}-{hashlib.sha256(model.encode()).hexdigest()[:8]}"

    def build_body(self, request: ProviderRequest, model: str) -> dict[str, Any]:
        messages: list[dict[str, Any]] = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        messages += [wire_message(m) for m in request.messages]
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
        }
        if self.name == "openai":
            body["max_completion_tokens"] = request.max_output_tokens
            if request.tools:
                body["reasoning_effort"] = "none"  # Required for function calls on Chat Completions.
        else:
            body["max_tokens"] = request.max_output_tokens
            body["gateway"] = GATEWAY_RETRY
            if request.temperature is not None:
                body["temperature"] = request.temperature
        if request.tools:
            body["tools"] = [
                {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.parameters}}
                for t in request.tools
            ]
            body["tool_choice"] = "auto"
        if request.response_schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "response", "schema": request.response_schema},
            }
        return body

    async def _attempt(self, model: str, request: ProviderRequest, timeout_s: float) -> ProviderResult:
        resp = await self._client.post(
            self._url,
            headers={**self._headers, "Idempotency-Key": self._idempotency_key(model)},
            json=self.build_body(request, model),
            timeout=timeout_s,
        )
        if resp.status_code >= 400:
            raise AttemptFailed(map_error(resp), parse_retry_after(resp.headers.get("retry-after")))
        if "empty_completion" in (resp.headers.get("x-gateway-warning") or ""):
            raise ProviderError("malformed", f"{model} returned an empty answer on every route. Rephrase the request or change model.")
        try:
            data = resp.json()
        except ValueError as exc:
            raise ProviderError("malformed", "Experiential returned a response that is not JSON.") from exc
        return map_response(data, model, provider=self.name)

    def _classify(self, exc: Exception) -> tuple[ProviderError, float | None]:
        if isinstance(exc, httpx.TimeoutException):
            return ProviderError("timeout", f"Experiential did not respond in time ({type(exc).__name__}).", retryable=True), None
        return ProviderError("unavailable", f"Experiential request failed: {type(exc).__name__}", retryable=True), None


def wire_message(m: Message) -> dict[str, Any]:
    if m.role == "tool":
        return {"role": "tool", "tool_call_id": m.call_id or "", "content": m.text}
    if m.role == "assistant" and m.tool_calls:
        return {
            "role": "assistant",
            "content": m.text or None,
            "tool_calls": [
                {"id": c.call_id or f"call_{i}", "type": "function",
                 "function": {"name": c.name, "arguments": json.dumps(c.arguments, separators=(",", ":"))}}
                for i, c in enumerate(m.tool_calls)
            ],
        }
    if m.images:
        return {"role": m.role, "content": [{"type": "text", "text": m.text}] + [
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img}"}} for img in m.images]}
    return {"role": m.role, "content": m.text}


def _error_fields(resp: httpx.Response) -> tuple[str, str, str | None]:
    try:
        err = resp.json().get("error") or {}
    except (ValueError, AttributeError):
        err = {}
    if not isinstance(err, dict):
        err = {}
    return str(err.get("code") or ""), str(err.get("message") or "")[:300], err.get("param")


def map_error(resp: httpx.Response) -> ProviderError:
    status = resp.status_code
    code, message, param = _error_fields(resp)
    detail = f"{code}: {message}" if code else (message or resp.reason_phrase)
    if status == 401:
        return ProviderError("auth", f"Experiential rejected the API key (401 {code or 'invalid_key'}).")
    if status == 402:
        return ProviderError("config", f"Experiential account action needed (402 {detail}).")
    if status == 403:
        if code == "model_not_granted":
            return ProviderError("config", f"Model not available to this key (403 model_not_granted). Check RAVEN_EXPERIENTIAL_MODEL against GET /v1/models.")
        return ProviderError("auth", f"Experiential refused the request (403 {detail}).")
    if status == 404:
        return ProviderError("config", f"Experiential endpoint or model not found (404 {detail}).")
    if status == 429:
        if code == "insufficient_quota":
            return ProviderError("rate_limited", f"Experiential credits or spend limit exhausted (429 {detail}). Add credits; not retried.", retryable=False)
        if code == "free_limit_reached":
            # The gateway's message names the window and its reset time; pass it on.
            return ProviderError("rate_limited", f"Free allowance used up for now (429 {message or code}).", retryable=True)
        return ProviderError("rate_limited", f"Experiential rate limit or capacity (429 {code or 'rate_limited'}).", retryable=code in RETRYABLE_429 or not code)
    if status == 400 or status == 409 or status == 422:
        if code == "context_length_exceeded":
            return ProviderError("malformed", "Conversation is too long for this model's context window (400 context_length_exceeded).")
        if code == "refusal":
            return ProviderError("malformed", f"The model refused this request on policy grounds (400 refusal). {message}".strip())
        if code == "unsupported_capability":
            return ProviderError("config", f"This model cannot serve the request ({param or 'capability'} unsupported). {message}".strip())
        return ProviderError("malformed", f"Experiential rejected the request ({status} {detail}).")
    if status == 499:
        return ProviderError("cancelled", "Request cancelled (499).")
    if status >= 500:
        return ProviderError("unavailable", f"Experiential service error ({status} {code or 'error'}).", retryable=True)
    return ProviderError("unavailable", f"Experiential error ({status} {detail}).", retryable=False)


def map_response(data: Any, model: str, *, provider: str = "experiential") -> ProviderResult:
    if not isinstance(data, dict):
        raise ProviderError("malformed", "Experiential returned an unexpected response shape.")
    choices = data.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        raise ProviderError("malformed", "Experiential returned no choices.")
    choice = choices[0]
    finish = choice.get("finish_reason")
    if finish == "length":
        raise ProviderError("output_limit", "Experiential reached the model output limit.")
    msg = choice.get("message") or {}
    text = msg.get("content") or ""
    if isinstance(text, list):  # content parts
        text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
    calls: list[ToolCall] = []
    for tc in msg.get("tool_calls") or []:
        fn = (tc or {}).get("function") or {}
        name = fn.get("name")
        if not name:
            raise ProviderError("malformed", "Experiential returned a tool call without a name.")
        raw = fn.get("arguments") or "{}"
        try:
            args = json.loads(raw) if isinstance(raw, str) else dict(raw)
        except (ValueError, TypeError) as exc:
            raise ProviderError("malformed", f"Tool call {name} has arguments that are not valid JSON.") from exc
        if not isinstance(args, dict):
            raise ProviderError("malformed", f"Tool call {name} arguments are not an object.")
        calls.append(ToolCall(name=name, arguments=args, call_id=tc.get("id")))
    if not text.strip() and not calls:
        raise ProviderError("malformed", f"Experiential returned an empty response (finish_reason={finish}).")
    usage = data.get("usage") or {}
    return ProviderResult(
        text=text,
        provider=provider,
        model=str(data.get("model") or model),
        simulated=False,
        tool_calls=calls,
        input_tokens=usage.get("prompt_tokens"),
        output_tokens=usage.get("completion_tokens"),
        finish_reason=finish,
    )
