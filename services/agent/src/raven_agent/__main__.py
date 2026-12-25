"""Entry point: `uv run raven-agent` or `python -m raven_agent`."""

from __future__ import annotations

import json
import logging
import os
import sys

import uvicorn

from .app import create_app
from .config import Settings
from .db import utcnow


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        settings = Settings.from_env()
    except ValueError as exc:
        print(f"raven-agent: configuration error: {exc}", file=sys.stderr)
        sys.exit(2)

    app = create_app(settings)
    if settings.desktop_control:
        from . import overlay

        overlay.start()
        app.state.runner.activity = overlay.activity
    info = settings.data_dir / "service.json"
    info.write_text(json.dumps({"host": settings.host, "port": settings.port, "pid": os.getpid(),
                                "started_at": utcnow()}), encoding="utf-8")
    try:
        # access_log off: request paths can contain chat IDs; keep logs minimal by default.
        uvicorn.run(app, host=settings.host, port=settings.port, log_level="info", access_log=False)
    finally:
        info.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
