"""Safety policy helpers for the browser loop (spec §3.3–3.5). Pure functions; enforcement lives in agent.py."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from .doc_tools import norm_url

COMMIT_RE = re.compile(r"\b(send|submit|book|pay|proceed|confirm|place order|buy|checkout)\b", re.IGNORECASE)
BOOKMYSHOW_ORDER_SUMMARY = re.compile(r"/order-summary/[^/]+/[^/]+/?", re.IGNORECASE)
BOOKMYSHOW_PAYMENT_METHODS = {
    "pay by any upi app": "method:upi",
    "debit/credit card": "method:card",
    "net banking": "method:net_banking",
}


def is_commit_control(element: dict[str, Any]) -> bool:
    if element.get("submit"):
        return True
    return element.get("role") in ("button", "link", "menuitem") and bool(COMMIT_RE.search(element.get("label") or ""))


FRAGMENT_HOSTS = {"mail.google.com"}  # single-page apps whose views (e.g. the open Gmail thread) live in the fragment


def key_url(url: str | None) -> str:
    """norm_url, but keeping the fragment on hosts where it names the view."""
    u = norm_url(url or "")
    try:
        parts = urlsplit((url or "").strip())
    except ValueError:
        return u
    if (parts.hostname or "").lower() in FRAGMENT_HOSTS and parts.fragment:
        return f"{u}#{parts.fragment}"
    return u


def control_key(url: str | None, element: dict[str, Any]) -> str:
    """What an approval is bound to: the page (view), the control's role and label, and its container (form/dialog)
    when the observation gives one. The element id itself is left out: ids do not survive a re-observation of
    a new document, but the container id does for the same document."""
    key = f"{key_url(url)}|{element.get('role')}|{(element.get('label') or '').strip().lower()}"
    parent = element.get("parent")
    return f"{key}|{parent}" if isinstance(parent, str) and parent else key


def payment_signal(obs: dict[str, Any]) -> list[str]:
    p = (obs.get("signals") or {}).get("payment") or {}
    if p.get("detected"):
        return list(p.get("signals") or [])
    try:
        url = urlsplit(obs.get("url") or "")
    except ValueError:
        return []
    if url.scheme != "https" or url.hostname != "in.bookmyshow.com" or not BOOKMYSHOW_ORDER_SUMMARY.fullmatch(url.path):
        return []
    # The contact form shares this URL. A choice of payment methods distinguishes the next view.
    labels = {
        " ".join((element.get("label") or "").casefold().split())
        for element in obs.get("elements", [])
        if element.get("role") == "button" and element.get("enabled")
    }
    methods = sorted(BOOKMYSHOW_PAYMENT_METHODS[label] for label in labels if label in BOOKMYSHOW_PAYMENT_METHODS)
    return methods if len(methods) >= 2 else []


def handover_signal(obs: dict[str, Any]) -> tuple[str, str] | None:
    h = (obs.get("signals") or {}).get("handover") or {}
    return (h.get("kind") or "handover", h.get("reason") or "Your turn") if h.get("detected") else None
