from __future__ import annotations

from ..config import Settings, load_experiential_api_key, load_gemini_api_key, load_openai_api_key, load_openai_model, load_openrouter_api_key
from .base import ModelProvider, ProviderError


def _single(settings: Settings, provider: str, model: str | None, *, rotation: bool = False) -> ModelProvider:
    """One provider. In a rotation it serves one model with one attempt: the rotation handles failures."""
    if provider == "experiential":
        from .experiential import ExperientialProvider

        return ExperientialProvider(
            model=model,
            api_key=load_experiential_api_key(),
            base_url=settings.experiential_base_url,
            fallback_models=() if rotation else settings.experiential_fallback_models,
            attempt_timeout_s=settings.experiential_attempt_timeout_s,
            **({"max_attempts": 1} if rotation else {}),
        )
    if provider == "openai":
        from .openai import OpenAIProvider

        return OpenAIProvider(model=model or settings.openai_model, api_key=load_openai_api_key(),
                              base_url=settings.openai_base_url, effort=settings.openai_effort,
                              attempt_timeout_s=settings.experiential_attempt_timeout_s,
                              **({"max_attempts": 1} if rotation else {}))
    if provider == "openrouter":
        from .openrouter import OpenRouterProvider

        return OpenRouterProvider(model=model or "", api_key=load_openrouter_api_key(), max_attempts=1,
                                  attempt_timeout_s=settings.experiential_attempt_timeout_s)
    if provider == "gemini":
        from .gemini import GeminiProvider

        return GeminiProvider(
            model=model,
            api_key=load_gemini_api_key(),
            fallback_models=() if rotation else settings.gemini_fallback_models,
            attempt_timeout_s=settings.gemini_attempt_timeout_s,
            **({"max_attempts": 1} if rotation else {}),
        )
    raise ProviderError("config", f"Unknown provider {provider!r}")


def _own_models(settings: Settings) -> list[str]:
    """What build_provider would use without OpenRouter, as rotation entries."""
    if settings.provider == "gemini" and settings.gemini_model:  # D080: only the Gemini key
        # No Raven-side cap: a 429 from Gemini costs half a second, an OpenRouter request is one of 50 a day.
        return [f"gemini:{m}@0" for m in (settings.gemini_model, *settings.gemini_fallback_models)]
    paid = [f"openai:{load_openai_model() or settings.openai_model}@0"] if load_openai_api_key() else []
    if paid or settings.model_rotation:
        return [*paid, *([settings.model_rotation] if settings.model_rotation else [])]
    if settings.provider == "experiential" and settings.experiential_model:
        return [f"experiential:{m}@0" for m in (settings.experiential_model, *settings.experiential_fallback_models)]
    return []


def free_vision(settings: Settings) -> bool:
    """D097: a free OpenRouter model that sees the screen is configured, so it drives PC tasks."""
    if settings.provider == "openai" or settings.only or not load_openrouter_api_key():
        return False
    from .openrouter import chosen

    return any(m.sees for m in chosen(settings.openrouter_models))


def build_live(settings: Settings, base: ModelProvider, frame, on_step) -> ModelProvider:
    """D091/D097: `base` with an open Gemini Live connection in front, for one PC task. Without a Gemini key, or when
    a free OpenRouter model that sees the screen is set up, it is just `base`."""
    if settings.provider == "openai":  # D098: Terra alone; the feed's newest pictures go with each step
        return base
    key = load_gemini_api_key()
    if not key or base.simulated or free_vision(settings):
        return base
    from .live import LiveProvider, connector

    return LiveProvider(base, model=settings.live_model, connect=connector(settings.live_model, key), frame=frame,
                        on_step=on_step)


def build_provider(settings: Settings, *, pc: bool = False) -> ModelProvider:
    if settings.provider == "offline_fixture":
        from .offline import OfflineFixtureProvider

        return OfflineFixtureProvider()
    if settings.provider == "openai":  # D098: the user's choice, so no other model steps in, whatever keys are saved
        return _single(settings, "openai", settings.openai_model)
    if settings.only:
        return _single(settings, settings.provider, settings.configured_model)
    if load_openrouter_api_key():
        # D089/D097: chat and browser work use the user's own setup first, then OpenRouter's free models. On the PC a
        # free model that sees the screen drives, and the own models take over at a limit or a fault.
        from .openrouter import chosen
        from .rotation import build_rotation

        free = chosen(settings.openrouter_models)
        if pc:
            names = [*(f"openrouter:{m.id}" for m in free if m.sees),
                     *(f"openrouter:{m.id}" for m in free if not m.sees), *_own_models(settings)]
        else:
            names = [*_own_models(settings), *(f"openrouter:{m.id}" for m in free)]
        return build_rotation(", ".join(names), settings.model_rpm,
                              lambda p, m: _single(settings, p, m, rotation=True), daily=settings.openrouter_daily)
    # A selected Gemini model must stay on the Gemini key, even with other keys saved.
    if settings.provider == "gemini" and settings.gemini_model:
        return _single(settings, "gemini", settings.gemini_model)
    if load_openai_api_key():
        # D078: the user's own OpenAI key comes first (paid, so no per-minute cap); the free models stay as fallback.
        from .rotation import build_rotation

        first = f"openai:{load_openai_model() or settings.openai_model}@0"
        return build_rotation(", ".join(x for x in (first, settings.model_rotation) if x), settings.model_rpm,
                              lambda p, m: _single(settings, p, m, rotation=True))
    if settings.model_rotation:
        from .rotation import build_rotation

        return build_rotation(settings.model_rotation, settings.model_rpm,
                              lambda p, m: _single(settings, p, m, rotation=True))
    if settings.provider == "experiential":
        return _single(settings, "experiential", settings.experiential_model)
    if settings.provider == "gemini":
        return _single(settings, "gemini", settings.gemini_model)
    raise ProviderError("config", f"Unknown RAVEN_PROVIDER {settings.provider!r}")
