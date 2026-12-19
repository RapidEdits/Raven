"""Per-installation secret used as a Bearer token by local clients (desktop main, native host)."""

from __future__ import annotations

import hmac
import os
import secrets
from pathlib import Path

TOKEN_FILE = "service-token"


def load_or_create_token(data_dir: Path) -> str:
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / TOKEN_FILE
    if path.exists():
        token = path.read_text(encoding="ascii").strip()
        if len(token) >= 64:
            return token
    token = secrets.token_hex(32)
    tmp = path.with_suffix(".tmp")
    # Written atomically. The data dir lives under the user's profile, which Windows restricts to that user.
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(token)
    os.replace(tmp, path)
    return token


def token_matches(expected: str, header_value: str | None) -> bool:
    if not header_value or not header_value.startswith("Bearer "):
        return False
    return hmac.compare_digest(expected.encode(), header_value[len("Bearer "):].strip().encode())
