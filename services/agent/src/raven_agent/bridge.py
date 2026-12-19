"""Service end of the browser link: one authenticated WebSocket from the native host, correlated requests.

    service --{"type":"request","id","method","params"}--> host --> extension background
    service <--{"type":"response","id","ok","result"|"error"}-- host <-- extension background

Only one browser link is live at a time; a new connection replaces the old one and fails its pending calls.
Every call has a timeout. Payloads are page data: they are never logged here.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

log = logging.getLogger("raven.bridge")

MAX_MESSAGE = 4 * 1024 * 1024
METHODS = {"observe", "act", "open_tab", "close_tab", "tab_info", "focus_tab", "gmail_read"}


class BridgeError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class BrowserBridge:
    def __init__(self) -> None:
        self._ws: WebSocket | None = None
        self._pending: dict[str, asyncio.Future[Any]] = {}
        self._ids = itertools.count(1)
        self.hello: dict[str, Any] | None = None
        self.host_hello: dict[str, Any] | None = None

    @property
    def connected(self) -> bool:
        return self._ws is not None and self.hello is not None

    def info(self) -> dict[str, Any]:
        return {
            "connected": self.connected,
            "host_connected": self._ws is not None,
            "extension_version": (self.hello or {}).get("extension_version"),
            "extension_id": (self.hello or {}).get("extension_id"),
        }

    async def serve(self, ws: WebSocket) -> None:
        """Run one host connection until it closes."""
        await ws.accept()
        old = self._ws
        self._ws, self.hello, self.host_hello = ws, None, None
        self._fail_pending("link_replaced", "A new browser link replaced this one.")
        if old is not None:
            try:
                await old.close(code=4000)
            except Exception:
                pass
        log.info("browser host connected")
        try:
            while True:
                raw = await ws.receive_text()
                if len(raw) > MAX_MESSAGE:
                    log.warning("dropping oversize message from host (%d bytes)", len(raw))
                    continue
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(msg, dict):
                    self._dispatch(msg)
        except WebSocketDisconnect:
            pass
        finally:
            if self._ws is ws:
                self._ws, self.hello = None, None
                self._fail_pending("browser_disconnected", "The browser link closed.")
                log.info("browser host disconnected")

    def _dispatch(self, msg: dict[str, Any]) -> None:
        kind = msg.get("type")
        if kind == "hello":
            self.hello = {k: msg.get(k) for k in ("extension_id", "extension_version", "user_agent")}
            log.info("extension hello: version %s", self.hello.get("extension_version"))
        elif kind == "host_hello":
            self.host_hello = {"host_version": msg.get("host_version")}
        elif kind == "response":
            fut = self._pending.pop(str(msg.get("id")), None)
            if fut is not None and not fut.done():
                fut.set_result(msg)
        # "event" and anything else: ignored for now

    def _fail_pending(self, code: str, message: str) -> None:
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(BridgeError(code, message))
        self._pending.clear()

    async def call(self, method: str, params: dict[str, Any], *, timeout_s: float = 30.0) -> Any:
        if method not in METHODS:
            raise BridgeError("bad_method", f"Unknown browser method {method!r}.")
        ws = self._ws
        if ws is None or self.hello is None:
            raise BridgeError("browser_not_connected",
                              "The Raven Chrome extension is not connected. Open Chrome with the extension loaded.")
        rid = f"r{next(self._ids)}"
        fut: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._pending[rid] = fut
        try:
            await ws.send_text(json.dumps({"type": "request", "id": rid, "method": method, "params": params},
                                          separators=(",", ":")))
            msg = await asyncio.wait_for(fut, timeout=timeout_s)
        except TimeoutError as exc:
            raise BridgeError("browser_timeout", f"The browser did not answer {method} within {timeout_s:g} s.") from exc
        finally:
            self._pending.pop(rid, None)
        if not msg.get("ok"):
            err = msg.get("error") or {}
            raise BridgeError(str(err.get("code") or "browser_error"), str(err.get("message") or "Browser error.")[:500])
        return msg.get("result")
