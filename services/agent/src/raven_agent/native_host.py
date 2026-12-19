"""Chrome native-messaging host: a thin, bounded relay between the Raven extension and the local service.

Chrome starts this process (registered under HKCU by scripts/install-native-host.ps1) when the extension
calls chrome.runtime.connectNative("com.raven.host"), and passes the caller's origin as the first argument.

    Chrome extension  <-- stdio frames (4-byte LE length + UTF-8 JSON) -->  this host
    this host         <-- WebSocket ws://127.0.0.1:<port>/browser/connect, Bearer per-install token -->  service

Rules:
* Only the registered extension origin is served (Chrome enforces allowed_origins; checked here again).
* Frames from Chrome are capped at 4 MB, frames to Chrome at Chrome's 1 MB limit; oversize or non-JSON
  messages are dropped and reported, never forwarded.
* Messages are relayed unchanged; correlation IDs are the endpoints' business. The host never logs payloads
  (page content), only message types and sizes.
* stdout carries frames only. Diagnostics go to <data dir>/native-host.log.
* The service may restart: the host reconnects with backoff and tells the extension the link state.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import struct
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, BinaryIO

HOST_NAME = "com.raven.host"
VERSION = "0.1.0"
MAX_FROM_CHROME = 4 * 1024 * 1024
MAX_TO_CHROME = 1024 * 1024  # Chrome refuses larger messages from a host

log = logging.getLogger("raven.native_host")


class FrameError(Exception):
    pass


def encode_frame(message: Any, limit: int = MAX_TO_CHROME) -> bytes:
    data = json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(data) > limit:
        raise FrameError(f"message of {len(data)} bytes exceeds the {limit} byte limit")
    return struct.pack("<I", len(data)) + data


def read_frame(stream: BinaryIO, limit: int = MAX_FROM_CHROME) -> Any | None:
    """Read one frame. Returns None at end of stream. Raises FrameError on oversize or bad JSON."""
    header = stream.read(4)
    if not header:
        return None
    if len(header) < 4:
        raise FrameError("truncated frame header")
    (length,) = struct.unpack("<I", header)
    if length > limit:
        # Drain so the stream stays aligned, then refuse.
        remaining = length
        while remaining:
            chunk = stream.read(min(remaining, 65536))
            if not chunk:
                break
            remaining -= len(chunk)
        raise FrameError(f"frame of {length} bytes exceeds the {limit} byte limit")
    body = stream.read(length)
    if len(body) < length:
        raise FrameError("truncated frame body")
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise FrameError("frame is not UTF-8 JSON") from exc


def data_dir() -> Path:
    base = os.environ.get("RAVEN_DATA_DIR") or str(Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Raven")
    return Path(base)


def service_endpoint(ddir: Path) -> tuple[str, str]:
    """(ws url, token). Port from service.json written by the running service, else RAVEN_PORT / default."""
    port = int(os.environ.get("RAVEN_PORT") or 47821)
    try:
        port = int(json.loads((ddir / "service.json").read_text(encoding="utf-8"))["port"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    token = (ddir / "service-token").read_text(encoding="utf-8").strip()
    return f"ws://127.0.0.1:{port}/browser/connect", token


class Relay:
    def __init__(self, stdin: BinaryIO, stdout: BinaryIO, ddir: Path) -> None:
        self.stdin, self.stdout, self.ddir = stdin, stdout, ddir
        self.loop: asyncio.AbstractEventLoop | None = None
        self.from_chrome: asyncio.Queue[Any] = asyncio.Queue()
        self.ws: Any = None
        self.hello: Any = None  # last hello from the extension, replayed on every (re)connect
        self.out_lock = threading.Lock()
        self.closed = asyncio.Event()

    def send_to_chrome(self, message: Any) -> None:
        try:
            frame = encode_frame(message)
        except FrameError as exc:
            log.warning("dropping message to extension: %s", exc)
            rid = message.get("id") if isinstance(message, dict) else None
            if rid is not None and isinstance(message, dict) and message.get("type") == "request":
                asyncio.ensure_future(self._to_service({"type": "response", "id": rid, "ok": False,
                    "error": {"code": "message_too_large", "message": str(exc)}}))
            return
        with self.out_lock:
            self.stdout.write(frame)
            self.stdout.flush()

    def _reader(self) -> None:
        """Blocking stdin reader thread: Chrome closes stdin when the port disconnects."""
        assert self.loop is not None
        while True:
            try:
                msg = read_frame(self.stdin)
            except FrameError as exc:
                log.warning("bad frame from extension: %s", exc)
                self.loop.call_soon_threadsafe(self.send_to_chrome, {"type": "error", "error": {"code": "bad_frame", "message": str(exc)}})
                continue
            except OSError:
                msg = None
            if msg is None:
                self.loop.call_soon_threadsafe(self.closed.set)
                return
            self.loop.call_soon_threadsafe(self.from_chrome.put_nowait, msg)

    async def _to_service(self, msg: Any) -> None:
        if self.ws is None:
            return
        try:
            await self.ws.send(json.dumps(msg, separators=(",", ":")))
        except Exception as exc:  # connection dropped; the service loop reconnects
            log.info("send to service failed: %s", type(exc).__name__)

    async def pump_chrome(self) -> None:
        while True:
            msg = await self.from_chrome.get()
            if not isinstance(msg, dict) or not isinstance(msg.get("type"), str):
                continue
            log.info("ext -> service: %s", msg.get("type"))
            if msg["type"] == "hello":
                self.hello = msg
            await self._to_service(msg)

    async def pump_service(self) -> None:
        import websockets

        delay = 0.5
        while not self.closed.is_set():
            try:
                url, token = service_endpoint(self.ddir)
                async with websockets.connect(url, additional_headers={"Authorization": f"Bearer {token}"},
                                              max_size=MAX_FROM_CHROME, open_timeout=5) as ws:
                    self.ws = ws
                    delay = 0.5
                    log.info("connected to service")
                    self.send_to_chrome({"type": "status", "service": "connected"})
                    await ws.send(json.dumps({"type": "host_hello", "host_version": VERSION}))
                    if self.hello is not None:
                        await ws.send(json.dumps(self.hello))
                    async for raw in ws:
                        try:
                            msg = json.loads(raw)
                        except ValueError:
                            continue
                        log.info("service -> ext: %s", msg.get("type") if isinstance(msg, dict) else "?")
                        self.send_to_chrome(msg)
            except (OSError, FileNotFoundError) as exc:
                log.info("service not reachable (%s); retrying in %.1f s", type(exc).__name__, delay)
            except Exception as exc:
                log.info("service link closed (%s); retrying in %.1f s", type(exc).__name__, delay)
            if self.ws is not None:
                self.ws = None
                self.send_to_chrome({"type": "status", "service": "disconnected"})
            try:
                await asyncio.wait_for(self.closed.wait(), timeout=delay)
            except TimeoutError:
                pass
            delay = min(delay * 2, 5.0)

    async def run(self) -> None:
        self.loop = asyncio.get_running_loop()
        threading.Thread(target=self._reader, daemon=True).start()
        tasks = [asyncio.ensure_future(self.pump_chrome()), asyncio.ensure_future(self.pump_service())]
        await self.closed.wait()
        log.info("extension disconnected; exiting")
        for t in tasks:
            t.cancel()
        if self.ws is not None:
            await self.ws.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="raven-native-host", add_help=False)
    parser.add_argument("--allowed", action="append", default=[], help="allowed extension ID (repeatable)")
    parser.add_argument("origin", nargs="?")
    args, _unknown = parser.parse_known_args(argv)  # Chrome also passes --parent-window=<n> on Windows

    ddir = data_dir()
    ddir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(ddir / "native-host.log", maxBytes=512_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    # Own handler on our logger (basicConfig is a no-op if logging was configured elsewhere).
    for old in list(log.handlers):
        log.removeHandler(old)
        old.close()
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False

    allowed = {f"chrome-extension://{i}/" for i in args.allowed}
    if not allowed or args.origin not in allowed:
        log.warning("refusing caller origin %r", args.origin)
        return 3
    log.info("started for %s", args.origin)
    asyncio.run(Relay(sys.stdin.buffer, sys.stdout.buffer, ddir).run())
    return 0


if __name__ == "__main__":
    sys.exit(main())
