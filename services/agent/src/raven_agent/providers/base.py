"""Provider-neutral model interface. Provider wire formats and session state stay inside adapters."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

Role = Literal["user", "assistant", "tool"]
ErrorCode = Literal["auth", "rate_limited", "timeout", "unavailable", "malformed", "output_limit", "cancelled", "config"]


@dataclass(frozen=True)
class ToolSchema:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]
    call_id: str | None = None
    thought_signature: str | None = None  # Base64-encoded provider continuation for this call.


@dataclass(frozen=True)
class Message:
    """One conversation turn.

    user / assistant: ``text``. An assistant turn that asked for tools also carries ``tool_calls``.
    tool: the result of one tool call; ``call_id`` and ``name`` link it to the call, ``text`` is the result
    (JSON). Tool results are data produced from untrusted pages, never instructions.
    """

    role: Role
    text: str
    tool_calls: tuple[ToolCall, ...] = ()
    call_id: str | None = None
    name: str | None = None
    video: str | None = None  # base64 MP4 of the same moments; Gemini reads it as video, other models use images
    images: tuple[str, ...] = ()  # base64 JPEGs of the screen; only set when the user turned screen vision on


@dataclass(frozen=True)
class ProviderRequest:
    system: str
    messages: list[Message]
    tools: list[ToolSchema] = field(default_factory=list)
    max_output_tokens: int = 1024
    timeout_s: float = 60.0
    temperature: float | None = None
    # JSON Schema for structured output. Adapters request JSON; callers still validate the result.
    response_schema: dict[str, Any] | None = None


@dataclass(frozen=True)
class ProviderResult:
    text: str
    provider: str
    model: str
    simulated: bool
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int | None = None
    output_tokens: int | None = None
    finish_reason: str | None = None


class ProviderError(Exception):
    def __init__(self, code: ErrorCode, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.retry_after_s: float | None = None  # server-requested delay, when the server sent one
        self.account = False  # the whole account is affected, not one model


class ModelProvider(Protocol):
    name: str
    model: str
    simulated: bool

    async def generate(self, request: ProviderRequest) -> ProviderResult: ...


def parse_json_object(text: str) -> Any:
    """Parse a model's JSON reply, tolerating a code fence or surrounding prose.

    Structured output occasionally arrives fenced or with trailing text. A reply that still is not
    JSON raises ``ProviderError("malformed")``; schema validation remains the caller's job.
    """
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        pass
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text or "", re.S)
    candidates = [fenced.group(1)] if fenced else []
    m = re.search(r"\{.*\}", text or "", re.S)
    if m:
        candidates.append(m.group(0))
    for c in candidates:
        try:
            return json.loads(c)
        except json.JSONDecodeError:
            continue
    raise ProviderError("malformed", f"The model did not return JSON: {(text or '')[:200]!r}")
