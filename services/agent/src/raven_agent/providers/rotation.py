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
* When only a brief overload stopped every model, the request goes round once more after a second.
* Models of one account with a shared limit (OpenRouter, D089) also share one count and one rest. Their calls are
  scarce, so a model that fails there rests for 5 minutes, and a malformed answer moves on as well. Their shared
  allowance can also have a daily cap (D097): at the cap every free model rests until midnight UTC, and the next
  request goes to the models behind them.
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
from datetime import UTC, datetime
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace

from .base import ModelProvider, ProviderError, ProviderRequest, ProviderResult

log = logging.getLogger("raven.provider")

WINDOW_S = 60.0
RATE_REST_S = 60.0
CONFIG_REST_S = 600.0
SHARED_FAIL_REST_S = 300.0


def _utc_day() -> str:
    return datetime.now(UTC).date().isoformat()


def _until_midnight() -> float:
    now = datetime.now(UTC)
    return max(1.0, 86400 - (now.hour * 3600 + now.minute * 60 + now.second + now.microsecond / 1e6))


@dataclass
class Pool:
    """The limit that all models of one account share."""

    rpm: int
    sent: deque[float] = field(default_factory=deque)
    rest_until: float = 0.0
    daily: int = 0  # 0: no daily cap
    day: str = ""
    used_today: int = 0

    def use(self, now: float) -> None:
        """Count one request. At the day's cap, every model of the account rests until midnight UTC."""
        today = _utc_day()
        if self.day != today:
            self.day, self.used_today = today, 0
        self.used_today += 1
        if self.daily and self.used_today >= self.daily:
            self.rest_until = max(self.rest_until, now + _until_midnight())


@dataclass
class Member:
    provider: ModelProvider
    rpm: int  # 0: no cap
    sent: deque[float] = field(default_factory=deque)
    rest_until: float = 0.0
    pool: Pool | None = None

    @property
    def limits(self) -> list[Member | Pool]:
        return [self, self.pool] if self.pool else [self]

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

    @property
    def takes_video(self) -> bool:
        """Whether the model that leads the rotation reads video; free vision models read stills only (D097)."""
        return bool(self.members and getattr(self.members[0].provider, "takes_video", True))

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
        return self._ready_at(m, now) <= now

    def _ready_at(self, m: Member, now: float) -> float:
        ready = now
        for limit in m.limits:
            while limit.sent and now - limit.sent[0] >= WINDOW_S:
                limit.sent.popleft()
            ready = max(ready, limit.rest_until, limit.sent[0] + WINDOW_S if limit.rpm and len(limit.sent) >= limit.rpm else now)
        return ready

    def _usable(self, m: Member, request: ProviderRequest) -> bool:
        check = getattr(m.provider, "_usable", None)
        return check is None or check(m.provider.model, request)

    def _rest(self, m: Member, exc: ProviderError, seconds: float) -> None:
        limit = m.pool if m.pool and getattr(exc, "account", False) else m
        limit.rest_until = self._clock() + seconds

    async def generate(self, request: ProviderRequest) -> ProviderResult:
        start = self._clock()
        deadline = start + request.timeout_s
        tried: set[int] = set()
        brief: set[int] = set()  # failed with an overload that is usually short
        again = True
        last: ProviderError | None = None
        self.stats["requests"] += 1
        while True:
            now = self._clock()
            usable = [i for i, m in enumerate(self.members) if i not in tried and self._usable(m, request)]
            pick = next((i for i in usable if self._free(self.members[i], now)), None)
            ready = min((self._ready_at(self.members[i], now) for i in usable), default=deadline)
            if pick is None and brief and again and ready >= deadline - 1.0 and deadline - now > 5.0:
                again = False
                tried -= brief
                await self._sleep(1.0)
                continue
            if not usable:
                raise last or ProviderError("config", "No model in RAVEN_MODEL_ROTATION supports this request.")
            if pick is None:
                # Every remaining model is at its cap or resting: wait for the first one to free up.
                if ready >= deadline - 1.0:
                    raise last or ProviderError(
                        "rate_limited", "Every model in the rotation is at its request limit; try again later.",
                        retryable=True)
                self.stats["waits"] += 1
                log.info("rotation: all models busy, waiting %.1f s", ready - now)
                await self._sleep(ready - now)
                continue
            m = self.members[pick]
            if pick != 0 and not tried:
                self.stats["rotations"] += 1
            for limit in m.limits:
                limit.sent.append(now)
            if m.pool:
                m.pool.use(now)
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
                    wait = getattr(exc, "retry_after_s", None)
                    self._rest(m, exc, wait or RATE_REST_S)
                    if wait and exc.retryable:
                        tried.discard(pick)  # the server said when: worth waiting for if no other model can answer
                elif exc.code in ("config", "auth"):
                    self._rest(m, exc, CONFIG_REST_S)
                elif m.pool and exc.code in ("unavailable", "timeout", "malformed"):
                    if exc.code != "malformed":
                        self._rest(m, exc, SHARED_FAIL_REST_S)
                elif exc.code == "unavailable":
                    brief.add(pick)
                elif exc.code != "timeout":
                    raise
                log.warning("rotation: %s failed (%s); trying the next model", m.label, exc.message)


def build_rotation(raw: str, default_rpm: int, make: Callable[[str, str], ModelProvider], *,
                   daily: int = 0) -> RotatingProvider:
    members: list[Member] = []
    pools: dict[str, Pool] = {}
    problems: list[str] = []
    for provider, model, rpm in parse_rotation(raw, default_rpm):
        try:
            made = make(provider, model)
            shared = getattr(made, "account_rpm", 0)
            pool = pools.setdefault(provider, Pool(shared, daily=daily)) if shared else None
            members.append(Member(made, 0 if shared else rpm, pool=pool))
        except ProviderError as exc:  # e.g. no key for one provider: use the others
            problems.append(f"{provider}:{model}: {exc.message}")
            log.warning("rotation: skipping %s:%s (%s)", provider, model, exc.message)
    if not members:
        raise ProviderError("config", "No model in RAVEN_MODEL_ROTATION is usable. " + " ".join(problems))
    return RotatingProvider(members)
