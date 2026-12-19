"""Rotate model calls across providers to stay under each model's request-per-minute limit (Skydive S7).

``RAVEN_MODEL_ROTATION`` lists models in order of preference, each as ``provider:model`` with an optional
``@rpm`` (default ``RAVEN_MODEL_RPM``, 10: the free tiers' per-model limit). ``@0`` means no Raven-side cap,
for a paid model such as GPT-6 Sol: list it first and Raven uses it whenever it answers.

Every request goes to the first model that has had fewer than ``rpm`` requests in the last 60 s and is not
resting. So a task spills over to the next model *before* the free limit is hit, instead of after a 429.

* 429 from a model: it rests for the server's ``Retry-After`` (else 60 s); the request moves on.
* Config errors (402 no credits, model not granted): the model rests for 10 minutes; the request moves on.
* 5xx or timeout: the request moves on; the model is not rested (overload is usually brief).
* Every model at its cap: wait for the oldest request to leave the window, within the request's timeout.
* Any other error (bad request, refusal, malformed answer) ends the request, as before.

Members are single-model providers with one attempt each, so the rotation, not each member, decides what
happens after a failure. One task can mix models: the agent assigns call IDs, and the Gemini adapter marks
tool calls it did not produce.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace

from .base import ModelProvider, ProviderError, ProviderRequest, ProviderResult

log = logging.getLogger("raven.provider")

WINDOW_S = 60.0
RATE_REST_S = 60.0
CONFIG_REST_S = 600.0


@dataclass
class Member:
    provider: ModelProvider
    rpm: int  # 0: no cap
    sent: deque[float] = field(default_factory=deque)
    rest_until: float = 0.0

    @property
    def label(self) -> str:
        return f"{self.provider.name}:{self.provider.model}"


def parse_rotation(raw: str, default_rpm: int) -> list[tuple[str, str, int]]:
    """``"gemini:m1, experiential:m2@0"`` -> ``[("gemini", "m1", 10), ("experiential", "m2", 0)]``."""
    out: list[tuple[str, str, int]] = []
    for entry in (e.strip() for e in raw.split(",")):
        if not entry:
            continue
        spec, _, rpm = entry.partition("@")
        provider, sep, model = spec.partition(":")
        if not sep or not provider.strip() or not model.strip():
            raise ProviderError("config", f"RAVEN_MODEL_ROTATION entry {entry!r} must be provider:model[@rpm].")
        try:
            limit = int(rpm) if rpm else default_rpm
        except ValueError as exc:
            raise ProviderError("config", f"RAVEN_MODEL_ROTATION entry {entry!r}: rpm must be a whole number.") from exc
        out.append((provider.strip(), model.strip(), max(0, limit)))
    if not out:
        raise ProviderError("config", "RAVEN_MODEL_ROTATION lists no models.")
    return out


class RotatingProvider:
    name = "rotation"
    simulated = False

    def __init__(
        self,
        members: list[Member],
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.members = members
        self.primary_model = members[0].label
        self.model = self.primary_model  # the model that served the last request
        self._clock = clock
        self._sleep = sleep
        self.stats = {"requests": 0, "rotations": 0, "rate_limited": 0, "waits": 0}

    def _free(self, m: Member, now: float) -> bool:
        while m.sent and now - m.sent[0] >= WINDOW_S:
            m.sent.popleft()
        return m.rest_until <= now and (m.rpm == 0 or len(m.sent) < m.rpm)

    def _usable(self, m: Member, request: ProviderRequest) -> bool:
        check = getattr(m.provider, "_usable", None)
        return check is None or check(m.provider.model, request)

    async def generate(self, request: ProviderRequest) -> ProviderResult:
        start = self._clock()
        deadline = start + request.timeout_s
        tried: set[int] = set()
        last: ProviderError | None = None
        self.stats["requests"] += 1
        while True:
            now = self._clock()
            usable = [i for i, m in enumerate(self.members) if i not in tried and self._usable(m, request)]
            if not usable:
                raise last or ProviderError("config", "No model in RAVEN_MODEL_ROTATION supports this request.")
            pick = next((i for i in usable if self._free(self.members[i], now)), None)
            if pick is None:
                # Every remaining model is at its cap or resting: wait for the first one to free up.
                ready = min(max(self.members[i].rest_until,
                                self.members[i].sent[0] + WINDOW_S if self.members[i].rpm and
                                len(self.members[i].sent) >= self.members[i].rpm else now) for i in usable)
                if ready >= deadline - 1.0:
                    raise last or ProviderError(
                        "rate_limited", "Every model in the rotation is at its per-minute limit; try again in a minute.",
                        retryable=True)
                self.stats["waits"] += 1
                log.info("rotation: all models busy, waiting %.1f s", ready - now)
                await self._sleep(ready - now)
                continue
            m = self.members[pick]
            if pick != 0 and not tried:
                self.stats["rotations"] += 1
            m.sent.append(now)
            remaining = deadline - now
            try:
                result = await m.provider.generate(replace(request, timeout_s=remaining))
                self.model = m.label
                return result
            except asyncio.CancelledError:
                raise
            except ProviderError as exc:
                last = exc
                tried.add(pick)
                if exc.code == "rate_limited":
                    self.stats["rate_limited"] += 1
                    m.rest_until = self._clock() + (getattr(exc, "retry_after_s", None) or RATE_REST_S)
                elif exc.code in ("config", "auth"):
                    m.rest_until = self._clock() + CONFIG_REST_S
                elif exc.code not in ("unavailable", "timeout"):
                    raise
                log.warning("rotation: %s failed (%s); trying the next model", m.label, exc.message)


def build_rotation(raw: str, default_rpm: int, make: Callable[[str, str], ModelProvider]) -> RotatingProvider:
    members: list[Member] = []
    problems: list[str] = []
    for provider, model, rpm in parse_rotation(raw, default_rpm):
        try:
            members.append(Member(make(provider, model), rpm))
        except ProviderError as exc:  # e.g. no key for one provider: use the others
            problems.append(f"{provider}:{model}: {exc.message}")
            log.warning("rotation: skipping %s:%s (%s)", provider, model, exc.message)
    if not members:
        raise ProviderError("config", "No model in RAVEN_MODEL_ROTATION is usable. " + " ".join(problems))
    return RotatingProvider(members)
