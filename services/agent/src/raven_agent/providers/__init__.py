from __future__ import annotations

from ..config import Settings, load_experiential_api_key, load_gemini_api_key, load_openai_api_key, load_openai_model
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
        # OpenAI's own API speaks the same Chat Completions format as the Experiential gateway.
        from .experiential import ExperientialProvider

        member = ExperientialProvider(model=model, api_key=load_openai_api_key(), base_url=settings.openai_base_url,
                                      fallback_models=(), attempt_timeout_s=settings.experiential_attempt_timeout_s,
                                      **({"max_attempts": 1} if rotation else {}))
        member.name, member.label = "openai", "OpenAI"
        return member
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


def build_provider(settings: Settings) -> ModelProvider:
    if settings.provider == "offline_fixture":
        from .offline import OfflineFixtureProvider

        return OfflineFixtureProvider()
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
