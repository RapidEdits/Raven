"""OpenRouter's free models (D089), behind the user's own models in the rotation.

Docs read 2026-12-26: limits, errors, free variant, reasoning, tool calling, images, provider logging.

* Every ``:free`` model shares one allowance per account: 20 requests a minute and 50 a day (1000 once the account has
  ever bought 10 credits). More models do not add requests; they only help when one model is busy or down.
* Only IDs ending in ``:free`` are ever sent, with a maximum price of 0, so a request cannot cost money.
* A 429 with ``X-RateLimit-Reset`` is the account's own limit: all OpenRouter models rest until then. Without it, one
  provider is busy and only that model rests.
* An error can also arrive inside a 200 reply, at the top level or on the choice.
* No app name, address or user detail is sent; OpenRouter's attribution headers are optional.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx

from .base import ProviderError, ProviderRequest, ProviderResult
from .experiential import ExperientialProvider, map_response
from .resilient import AttemptFailed, parse_retry_after

BASE_URL = "https://openrouter.ai/api/v1"
ACCOUNT_RPM = 20


@dataclass(frozen=True)
class FreeModel:
    id: str
    name: str
    sees: bool  # accepts pictures, so it can work from the screen
    reasoning: dict[str, Any]  # the least thinking the model allows: Raven asks one small step at a time
    data: str  # what its provider declares about prompts (2026-12-26)
    used: bool = True


# Order of preference; pictures go to the first one that sees. All support tools.
MODELS = (
    FreeModel("z-ai/glm-5.3:free", "GLM 5.3", False, {"effort": "low"}, "not kept"),
    FreeModel("prime-intellect/intellect-4:free", "INTELLECT-4", False, {"effort": "low"}, "not kept"),
    FreeModel("particle-ai/particle-1:free", "Particle-1", True, {"effort": "low"}, "not kept"),
    # NVIDIA trains on what its free models are sent (the user chose them, D090). They come after the models that keep
    # nothing, so the screen goes to Particle-1 first.
    FreeModel("nvidia/nemotron-3.5-super-vl:free", "Nemotron 3.5 Super VL", True, {"enabled": False}, "used for training"),
    FreeModel("google/gemma-4-31b-it:free", "Gemma 4 31B", True, {"enabled": False}, "kept up to 55 days"),
    FreeModel("google/gemma-4-26b-a4b-it:free", "Gemma 4 26B", True, {"enabled": False}, "kept up to 55 days"),
    FreeModel("nvidia/nemotron-3.5-lightning:free", "Nemotron 3.5 Lightning", False, {"enabled": False}, "used for training"),
    FreeModel("nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free", "Nemotron 3 Nano Omni", True, {"enabled": False},
              "used for training"),
    FreeModel("recursive/flint-v1.1:free", "Flint 1.1", False, {"effort": "low"}, "kept up to 30 days"),
    # Off: 0% uptime on 2026-12-26, and a failed try can cost one of the day's requests. RAVEN_OPENROUTER_MODELS can name it.
    FreeModel("nvidia/nemotron-3-ultra-550b-a55b:free", "Nemotron 3 Ultra", False, {"effort": "none"}, "used for training", False),
)
_BY_ID = {m.id: m for m in MODELS}


def chosen(names: tuple[str, ...] = ()) -> list[FreeModel]:
    """The models to use: the user's own list if set, otherwise the ones above that are on."""
    if not names:
        return [m for m in MODELS if m.used]
    return [_BY_ID.get(n) or FreeModel(n, n, False, {}, "unknown") for n in names if n.endswith(":free")]


class OpenRouterProvider(ExperientialProvider):
    name = "openrouter"
    label = "OpenRouter"
    model_env = "RAVEN_OPENROUTER_MODELS"
    account_rpm = ACCOUNT_RPM  # read by the rotation: one shared count for all of this account's models
    takes_video = False  # stills only: the video clip is dropped before it is sent (D097)

    def __init__(self, *, model: str, api_key: str | None, **kw: Any) -> None:
        if not model.endswith(":free"):
            raise ProviderError("config", f"{model} is not a free OpenRouter model (its ID must end in :free).")
        if not api_key:
            raise ProviderError("config", "No OpenRouter API key. Add it in Raven's settings.")
        super().__init__(model=model, api_key=api_key, base_url=BASE_URL, **kw)

    def _usable(self, model: str, request: ProviderRequest) -> bool:
        info = _BY_ID.get(model)
        return bool(info and info.sees) or not any(m.images or m.video for m in request.messages)

    def build_body(self, request: ProviderRequest, model: str) -> dict[str, Any]:
        body = super().build_body(request, model)
        body.pop("gateway", None)
        body["max_tokens"] = max(4096, request.max_output_tokens)  # thinking counts toward this
        body["provider"] = {"max_price": {"prompt": 0, "completion": 0}}
        if (info := _BY_ID.get(model)) and info.reasoning:
            body["reasoning"] = {**info.reasoning, "exclude": True}
        return body

    async def _attempt(self, model: str, request: ProviderRequest, timeout_s: float) -> ProviderResult:
        resp = await self._client.post(self._url, headers=self._headers, json=self.build_body(request, model), timeout=timeout_s)
        try:
            data = resp.json()
        except ValueError:
            data = {}
        choices = data.get("choices") if isinstance(data, dict) else None
        error = (data.get("error") if isinstance(data, dict) else None) or (
            choices[0].get("error") if choices and isinstance(choices[0], dict) else None)
        if resp.status_code >= 400 or error:
            raise failure(resp, error if isinstance(error, dict) else {}, model)
        try:
            return map_response(data, model, provider=self.name)
        except ProviderError as exc:
            raise ProviderError(exc.code, exc.message.replace("Experiential", f"OpenRouter's {model}")) from exc

    def _classify(self, exc: Exception) -> tuple[ProviderError, float | None]:
        code = "timeout" if isinstance(exc, httpx.TimeoutException) else "unavailable"
        return ProviderError(code, f"OpenRouter request failed: {type(exc).__name__}", retryable=True), None


def failure(resp: httpx.Response, error: dict[str, Any], model: str) -> AttemptFailed:
    code = error.get("code")
    status = resp.status_code if resp.status_code >= 400 else code if isinstance(code, int) else 502
    said = str(error.get("message") or resp.reason_phrase)[:240]
    if status == 429:
        reset = _reset_in(resp.headers.get("x-ratelimit-reset"))
        wait = parse_retry_after(resp.headers.get("retry-after")) or reset
        err = ProviderError("rate_limited", "OpenRouter's free allowance is used up for now." if reset is not None
                            else f"{model} is busy on OpenRouter (429).", retryable=True)
        err.account = reset is not None
        return AttemptFailed(err, wait)
    if status in (401, 402):  # a refused key, or an account in debt: no other model on it will answer either
        err = ProviderError("auth" if status == 401 else "config",
                            "OpenRouter refused the API key." if status == 401 else f"OpenRouter needs account action (402 {said}).")
        err.account = True
        return AttemptFailed(err)
    if status in (403, 404):
        return AttemptFailed(ProviderError("config", f"{model} is not available to this OpenRouter account ({status} {said})."))
    if status == 408 or status >= 500:
        return AttemptFailed(ProviderError("timeout" if status == 408 else "unavailable",
                                           f"{model} is not answering on OpenRouter ({status}).", retryable=True))
    return AttemptFailed(ProviderError("malformed", f"OpenRouter rejected the request ({status} {said})."))


def _reset_in(value: str | None) -> float | None:
    """X-RateLimit-Reset is a time in milliseconds since 1970."""
    try:
        return max(1.0, float(value) / 1000 - time.time()) if value else None
    except ValueError:
        return None
