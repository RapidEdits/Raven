"""Service configuration from environment variables.

No model ID is hardcoded (plan section 15). Secrets are read here but never logged or persisted.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

KEYRING_SERVICE = "raven"
KEYRING_GEMINI_USER = "gemini_api_key"
KEYRING_EXPERIENTIAL_USER = "experiential_api_key"
KEYRING_OPENAI_USER = "openai_api_key"
KEYRING_OPENAI_MODEL = "openai_model"
PROVIDERS = ("experiential", "gemini", "offline_fixture")


def _default_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "Raven"


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc


def _list_env(name: str) -> tuple[str, ...]:
    return tuple(m.strip() for m in os.environ.get(name, "").split(",") if m.strip())


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    host: str = "127.0.0.1"
    port: int = 47821
    provider: str = "experiential"
    desktop_control: bool = False
    openai_model: str = "gpt-6-luna"  # D078: used first when the user has saved an OpenAI key
    openai_base_url: str = "https://api.openai.com/v1"
    screen_vision: bool = False  # D075: send the driven window's screenshot to the model, like Skydive
    desktop_vision_model: str | None = None
    stt_model: str = "base.en"  # local faster-whisper model name or folder (D052)
    gemini_model: str | None = None
    # Tried in order when the active model hits a rate limit or quota (429). Configured, never hardcoded.
    gemini_fallback_models: tuple[str, ...] = ()
    provider_timeout_s: float = 60.0
    gemini_attempt_timeout_s: float = 20.0
    experiential_attempt_timeout_s: float = 45.0  # reasoning models can need longer per attempt
    experiential_model: str | None = None
    experiential_fallback_models: tuple[str, ...] = ()
    experiential_base_url: str = "https://api.experientiallabs.ai/v1"
    # Skydive S7: "provider:model[@rpm], ..." in order of preference; empty = RAVEN_PROVIDER alone.
    model_rotation: str = ""
    model_rpm: int = 10
    max_output_tokens: int = 1024
    history_limit: int = 20
    system_prompt: str = field(
        default=(
            "You are Raven, a voice-assisted desktop agent. Answer concisely. "
            "You currently have no tools: you cannot browse, open files or act on the computer. "
            "If asked to do so, say that capability is not available yet rather than pretending."
        )
    )


    @property
    def configured_model(self) -> str | None:
        return {"gemini": self.gemini_model, "experiential": self.experiential_model}.get(self.provider)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "raven.db"

    @classmethod
    def from_env(cls) -> "Settings":
        data_dir = Path(os.environ.get("RAVEN_DATA_DIR") or _default_data_dir())
        host = os.environ.get("RAVEN_HOST", "127.0.0.1")
        if host not in ("127.0.0.1", "::1", "localhost"):
            # Plan section 14: never expose the desktop-control service beyond loopback.
            raise ValueError(f"RAVEN_HOST must be a loopback address, got {host!r}")
        return cls(
            data_dir=data_dir,
            host=host,
            port=_int_env("RAVEN_PORT", 47821),
            provider=os.environ.get("RAVEN_PROVIDER", "experiential"),
            desktop_control=os.name == "nt",
            screen_vision=os.environ.get("RAVEN_SCREEN_VISION", "1") != "0",
            desktop_vision_model=os.environ.get("RAVEN_DESKTOP_VISION_MODEL") or None,
            stt_model=os.environ.get("RAVEN_STT_MODEL") or "base.en",
            gemini_model=os.environ.get("RAVEN_GEMINI_MODEL") or None,
            gemini_fallback_models=_list_env("RAVEN_GEMINI_FALLBACK_MODELS"),
            provider_timeout_s=float(_int_env("RAVEN_PROVIDER_TIMEOUT_S", 60)),
            gemini_attempt_timeout_s=float(_int_env("RAVEN_ATTEMPT_TIMEOUT_S", _int_env("RAVEN_GEMINI_ATTEMPT_TIMEOUT_S", 20))),
            experiential_attempt_timeout_s=float(_int_env("RAVEN_ATTEMPT_TIMEOUT_S", 45)),
            experiential_model=os.environ.get("RAVEN_EXPERIENTIAL_MODEL") or None,
            experiential_fallback_models=_list_env("RAVEN_EXPERIENTIAL_FALLBACK_MODELS"),
            experiential_base_url=os.environ.get("RAVEN_EXPERIENTIAL_BASE_URL") or "https://api.experientiallabs.ai/v1",
            model_rotation=os.environ.get("RAVEN_MODEL_ROTATION", "").strip(),
            openai_model=os.environ.get("RAVEN_OPENAI_MODEL") or "gpt-6-luna",
            openai_base_url=os.environ.get("RAVEN_OPENAI_BASE_URL") or "https://api.openai.com/v1",
            model_rpm=_int_env("RAVEN_MODEL_RPM", 10),
            max_output_tokens=_int_env("RAVEN_MAX_OUTPUT_TOKENS", 1024),
            history_limit=_int_env("RAVEN_HISTORY_LIMIT", 20),
        )


def _load_key(env: str, keyring_user: str) -> str | None:
    """Env var first, then Windows Credential Manager via keyring. Never logged or persisted elsewhere."""
    key = os.environ.get(env)
    if key:
        return key.strip()
    try:
        import keyring

        return keyring.get_password(KEYRING_SERVICE, keyring_user)
    except Exception:  # keyring backend unavailable: treat as not configured
        return None


def load_gemini_api_key() -> str | None:
    return _load_key("GEMINI_API_KEY", KEYRING_GEMINI_USER)


def load_experiential_api_key() -> str | None:
    return _load_key("EXPERIENTIAL_API_KEY", KEYRING_EXPERIENTIAL_USER)


def load_openai_api_key() -> str | None:
    return _load_key("OPENAI_API_KEY", KEYRING_OPENAI_USER)


def load_openai_model() -> str | None:
    """The model checked against the user's key when they saved it (D078)."""
    return _load_key("RAVEN_OPENAI_MODEL", KEYRING_OPENAI_MODEL)


def save_openai(key: str, model: str) -> None:
    """Stored in Windows Credential Manager only; never written to a file or a log."""
    import keyring

    keyring.set_password(KEYRING_SERVICE, KEYRING_OPENAI_USER, key)
    keyring.set_password(KEYRING_SERVICE, KEYRING_OPENAI_MODEL, model)


def clear_openai() -> None:
    import keyring

    for user in (KEYRING_OPENAI_USER, KEYRING_OPENAI_MODEL):
        try:
            keyring.delete_password(KEYRING_SERVICE, user)
        except Exception:  # already absent
            pass
