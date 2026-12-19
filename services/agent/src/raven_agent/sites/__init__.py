"""Site recipes (spec §3.1): short how-to notes for sites Raven demos on. Plain text, one file per site."""
from __future__ import annotations
from importlib.resources import files
from urllib.parse import urlsplit

SITES = {"gmail": ("mail.google.com",), "bookmyshow": ("bookmyshow.com",)}

def recipe_for(url: str | None) -> tuple[str, str] | None:
    if not url:
        return None
    host = (urlsplit(url).hostname or "").lower()
    for name, hosts in SITES.items():
        if any(host == h or host.endswith("." + h) for h in hosts):
            return name, files(__package__).joinpath(f"{name}.md").read_text(encoding="utf-8")
    return None
