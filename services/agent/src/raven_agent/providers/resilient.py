"""Shared request policy for remote model providers (Gemini, Experiential, ...).

Ported from the JP Browser project (src/ai/http.ts, RequestManager.ts) and hardened after live runs:

* Transient failures (5xx, network) are retried with exponential backoff (0.8 s, 1.6 s, ...), honouring a
  server-requested delay (``Retry-After`` etc.), capped at 30 s.
* Rate limit / quota (429) moves to the next model in the configured fallback pool; the switch sticks for
  ``switch_cooldown_s`` (default 120 s, since free and per-minute limits reset), then requests try the
  primary model again. With no fallback left, a retryable 429 is backed off and retried on the same model.
* Each attempt is capped (default 20 s). A model that hangs past it hands the request to the next fallback
  model at once; with none left it is retried on the same model.
* A model still failing with 5xx after its retries hands this request to the next fallback model, without
  making the switch sticky (overload is usually brief).
* A fallback model the key cannot use (config error) is skipped.
* Identical concurrent requests share one network call; results are never cached.
* Counters are exposed for /status. The whole sequence stays inside ``request.timeout_s``.

Subclasses implement ``_attempt`` (one network call to one model) and may override ``_classify`` and
``_usable``. ``_attempt`` raises ``AttemptFailed`` for a classified, possibly retryable failure; a plain
``ProviderError`` (e.g. an unparseable success response) ends the request immediately.
"""

from __future__ import annotations

import asyncio
import hashlib
import time
import json
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from .base import ProviderError, ProviderRequest, ProviderResult

log = logging.getLogger("raven.provider")

MAX_RETRY_DELAY_S = 30.0
ModelSwitchHook = Callable[[str, str, str], None]


class AttemptFailed(Exception):
    """One attempt failed in a classified way; the retry loop decides what happens next."""

    def __init__(self, error: ProviderError, retry_after_s: float | None = None) -> None:
        super().__init__(error.message)
        self.error = error
        self.retry_after_s = retry_after_s


def parse_retry_after(value: str | None) -> float | None:
    """HTTP Retry-After: delta-seconds or an HTTP date."""
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            return max(0.0, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError):
            return None


def request_key(request: ProviderRequest) -> str:
    raw = json.dumps(asdict(request), sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


class ResilientProvider:
    name = "provider"
    label = "Provider"  # human name used in messages
    model_env = "RAVEN_MODEL"
    simulated = False

    def __init__(
        self,
        *,
        model: str,
        fallback_models: Sequence[str] = (),
        max_attempts: int = 3,
        base_delay_s: float = 0.8,
        attempt_timeout_s: float = 20.0,
        on_model_switch: ModelSwitchHook | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        switch_cooldown_s: float = 120.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.primary_model = model
        self._switch_cooldown_s = switch_cooldown_s
        self._clock = clock
        self._switched_at: float | None = None
        self.model = model  # active model; changes after a rate-limit fallback
        self.pool: list[str] = [model, *[m for m in dict.fromkeys(fallback_models) if m and m != model]]
        self._max_attempts = max(1, max_attempts)
        self._base_delay_s = base_delay_s
        self._attempt_timeout_s = attempt_timeout_s
        self._on_model_switch = on_model_switch
        self._sleep = sleep
        self._inflight: dict[str, asyncio.Task[ProviderResult]] = {}
        self.stats = {"network": 0, "deduped": 0, "retries": 0, "rate_limited": 0, "model_switches": 0,
                      "overload_fallbacks": 0, "attempt_timeouts": 0}

    # ---- subclass hooks ----------------------------------------------------------------------

    async def _attempt(self, model: str, request: ProviderRequest, timeout_s: float) -> ProviderResult:
        raise NotImplementedError

    def _classify(self, exc: Exception) -> tuple[ProviderError, float | None]:
        """Unexpected exception from an attempt (network, SDK). Default: retryable unavailable."""
        return ProviderError("unavailable", f"{self.label} request failed: {type(exc).__name__}", retryable=True), None

    def _usable(self, model: str, request: ProviderRequest) -> bool:
        return True

    # ---- public --------------------------------------------------------------------------------

    async def generate(self, request: ProviderRequest) -> ProviderResult:
        key = request_key(request)
        task = self._inflight.get(key)
        if task is not None:
            self.stats["deduped"] += 1
        else:
            task = asyncio.ensure_future(self._generate(request))
            self._inflight[key] = task
            task.add_done_callback(lambda _t, k=key: self._inflight.pop(k, None))
        # shield: one caller being cancelled must not cancel the call another caller shares.
        return await asyncio.shield(task)

    # ---- retry / fallback loop -----------------------------------------------------------------

    def _timeout(self, request: ProviderRequest) -> ProviderError:
        return ProviderError("timeout", f"{self.label} did not respond within {request.timeout_s:g} s.", retryable=True)

    async def _generate(self, request: ProviderRequest) -> ProviderResult:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + request.timeout_s
        cooled = self._switched_at is not None and self._clock() - self._switched_at >= self._switch_cooldown_s
        if self.model != self.primary_model and cooled:
            log.info("%s returning to primary model %s after cooldown", self.name, self.primary_model)
            self.model, self._switched_at = self.primary_model, None
        tried: set[str] = set()
        model = self._first_usable_model(request, tried)
        attempt = 0
        tag = self.name
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise self._timeout(request)
            # Cap each attempt so one hung call cannot use the whole budget and starve the fallbacks.
            budget = min(remaining, self._attempt_timeout_s)
            self.stats["network"] += 1
            started = loop.time()
            try:
                result = await asyncio.wait_for(self._attempt(model, request, budget), timeout=budget)
                log.info("%s %s ok in %.1f s", tag, model, loop.time() - started)
                return result
            except TimeoutError as exc:
                if budget >= remaining:
                    raise self._timeout(request) from exc
                self.stats["attempt_timeouts"] += 1
                err = ProviderError("timeout", f"{model} did not respond within {budget:g} s.", retryable=True)
                hint = None
            except asyncio.CancelledError:
                raise
            except AttemptFailed as exc:
                err, hint = exc.error, exc.retry_after_s
                err.retry_after_s = hint  # read by the rotation (rotation.py) to rest a rate-limited model
            except ProviderError:
                raise
            except Exception as exc:
                err, hint = self._classify(exc)
            log.warning("%s %s attempt failed after %.1f s: %s", tag, model, loop.time() - started, err.message)

            if err.code == "timeout":
                # A hung model is unlikely to answer on an immediate retry: prefer the next model.
                tried.add(model)
                nxt = self._next_model(request, tried)
                if nxt is not None:
                    self.stats["overload_fallbacks"] += 1
                    model, attempt = nxt, 0
                    continue

            if err.code == "rate_limited":
                self.stats["rate_limited"] += 1
                nxt = self._next_model(request, tried | {model})
                if nxt is not None:
                    self._switch(model, nxt, err.message)
                    tried.add(model)
                    model, attempt = nxt, 0
                    continue
            elif err.code == "config" and model != self.primary_model:
                # A fallback model the key cannot use is skipped, not fatal.
                log.warning("%s fallback model %s unusable: %s", tag, model, err.message)
                tried.add(model)
                nxt = self._next_model(request, tried)
                if nxt is not None:
                    model, attempt = nxt, 0
                    continue
                raise err
            if not err.retryable:
                raise err

            attempt += 1
            if attempt >= self._max_attempts:
                if err.code in ("unavailable", "timeout"):
                    # Overloaded / failing model: try the next model for this request only (not sticky).
                    tried.add(model)
                    nxt = self._next_model(request, tried)
                    if nxt is not None:
                        self.stats["overload_fallbacks"] += 1
                        log.warning("%s %s still failing after %d attempts (%s); trying %s",
                                    tag, model, attempt, err.message, nxt)
                        model, attempt = nxt, 0
                        continue
                if err.code == "rate_limited" and len(self.pool) > 1:
                    raise ProviderError(
                        "rate_limited",
                        f"All configured {self.label} models reached their rate limit or quota (429).",
                        retryable=True,
                    )
                raise err
            delay = min(hint if hint is not None else self._base_delay_s * 2 ** (attempt - 1), MAX_RETRY_DELAY_S)
            if loop.time() + delay >= deadline:
                raise err
            self.stats["retries"] += 1
            await self._sleep(delay)

    def _first_usable_model(self, request: ProviderRequest, tried: set[str]) -> str:
        if self._usable(self.model, request):
            return self.model
        nxt = self._next_model(request, tried | {self.model})
        if nxt is None:
            raise ProviderError("config", f"No configured {self.label} model supports this request (active: {self.model}).")
        return nxt

    def _next_model(self, request: ProviderRequest, tried: set[str]) -> str | None:
        return next((m for m in self.pool if m not in tried and self._usable(m, request)), None)

    def _switch(self, prev: str, nxt: str, reason: str) -> None:
        self.stats["model_switches"] += 1
        if prev == self.model:
            self.model = nxt
            self._switched_at = self._clock()
        log.warning("%s model switch %s -> %s (%s)", self.name, prev, nxt, reason)
        if self._on_model_switch:
            self._on_model_switch(prev, nxt, reason)
