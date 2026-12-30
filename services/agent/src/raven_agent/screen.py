"""Live screen feed (D083): the screen Raven works on, recorded for as long as it drives.

Frames stay in memory (never on disk) for a few seconds. The model gets everything since its last look; the app shows
the same frames, so the user sees exactly what is shared. Windows that must stay private (password managers, terminals,
security prompts, other agents and Raven itself) are painted black before a frame is stored. When Raven cannot tell
which windows are on screen, it stores no frame.
"""

from __future__ import annotations

import base64
import ctypes as ct
import io
import logging
import re
import shutil
import subprocess
import threading
import time
from collections import deque
from collections.abc import Callable
from ctypes import wintypes as wt
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageGrab

log = logging.getLogger("raven.screen")

FPS = 4
KEEP_S = 10  # the longest stretch between two looks the model can still watch
WIDTH = 1280
# Private whatever the program is called; also matched against titles (a browser on its password page).
SENSITIVE = re.compile(r"password|passkey|keepass|bitwarden|1password|lastpass|dashlane|nordpass|proton ?pass|enpass|"
                       r"roboform|authenticator|credential|windows security|recovery phrase|seed phrase", re.I)
Rect = tuple[int, int, int, int]


def solid(style: int, program: str) -> bool:
    """Does this window hide what is behind it? LAYERED and NOREDIRECTIONBITMAP windows may be see-through, but Chrome and
    Edge draw their ordinary windows solid with the second one. Counting them as glass blacked out the page Raven was
    working on whenever a private window, such as Raven's own, was behind it (D086)."""
    return not style & 0x80000 and (not style & 0x200000 or program.lower() in {"chrome.exe", "msedge.exe"})


def private_mask(windows: list[tuple[Rect, bool, bool]], bounds: Rect) -> Image.Image | None:
    """What to paint black inside ``bounds``. ``windows`` is front to back: (rectangle, private, hides what is behind)."""
    if not any(private for _, private, _ in windows):
        return None
    left, top, right, bottom = bounds
    mask = Image.new("L", (right - left, bottom - top), 0)
    draw = ImageDraw.Draw(mask)
    for (l, t, r, b), private, opaque in reversed(windows):
        if (private or opaque) and r > l and b > t:
            draw.rectangle((l - left, t - top, r - left - 1, b - top - 1), fill=255 if private else 0)
    return mask if mask.getbbox() else None


RESTING = 0.5  # percent of the picture: a blinking caret or a small animation is not a page still loading


def differs(before: Image.Image | None, after: Image.Image | None) -> bool:
    """Did anything visible change? Unknown counts as changed, so Raven never claims "nothing happened" on a guess."""
    if before is None or after is None or before.size != after.size:
        return True
    changed = ImageChops.difference(before, after).point(lambda v: 255 if v > 24 else 0)
    return changed.histogram()[255] >= 6


def moved(before: Image.Image | None, after: Image.Image | None) -> float:
    """The share of the picture that changed, in percent; 100 when that cannot be told."""
    if before is None or after is None or before.size != after.size:
        return 100.0
    changed = ImageChops.difference(before, after).point(lambda v: 255 if v > 24 else 0)
    return changed.histogram()[255] * 100 / (before.size[0] * before.size[1])


class ScreenFeed:
    def __init__(self, target: Callable[[], int | None], blocked: set[str]) -> None:
        self.target = target  # the driven window's handle, or None before Raven has picked one
        self.blocked = blocked
        self.frames: deque[tuple[float, bytes]] = deque(maxlen=FPS * KEEP_S)
        self.looked_at: float | None = None  # when the model last got the feed
        self._until = 0.0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._paths: dict[int, tuple[float, Path | None]] = {}
        self._user = user = ct.WinDLL("user32", use_last_error=True)
        user.GetForegroundWindow.restype = wt.HWND
        user.MonitorFromWindow.argtypes, user.MonitorFromWindow.restype = [wt.HWND, wt.DWORD], wt.HANDLE
        user.GetMonitorInfoW.argtypes = [wt.HANDLE, ct.c_void_p]
        user.GetWindowRect.argtypes = [wt.HWND, ct.POINTER(wt.RECT)]
        user.GetWindowLongW.argtypes = [wt.HWND, ct.c_int]
        user.IsWindowVisible.argtypes = user.IsIconic.argtypes = [wt.HWND]
        user.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ct.c_int]
        user.GetWindowThreadProcessId.argtypes = [wt.HWND, ct.POINTER(wt.DWORD)]
        user.SetThreadDpiAwarenessContext.argtypes = [ct.c_void_p]
        user.SetThreadDpiAwarenessContext.restype = ct.c_void_p
        self._kernel = kernel = ct.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes, kernel.OpenProcess.restype = [wt.DWORD, wt.BOOL, wt.DWORD], wt.HANDLE
        kernel.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ct.POINTER(wt.DWORD)]
        kernel.CloseHandle.argtypes = [wt.HANDLE]

    # ---- recording ---------------------------------------------------------------------------------------

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._record, name="raven-screen", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(2)  # so a frame in progress is not stored after the buffer is emptied
        self.frames.clear()

    def _record(self) -> None:
        while not self._stop.is_set():
            started = time.monotonic()
            image = self.grab()
            if image is not None:
                frame = _jpeg(_fit(image, WIDTH), 75)
                if not self._stop.is_set():
                    self.frames.append((time.monotonic(), frame))
            self._stop.wait(max(0.02, 1 / FPS - (time.monotonic() - started)))

    def monitor(self) -> Rect:
        class Info(ct.Structure):
            _fields_ = [("size", wt.DWORD), ("monitor", wt.RECT), ("work", wt.RECT), ("flags", wt.DWORD)]

        info = Info(size=ct.sizeof(Info))
        handle = self.target() or self._user.GetForegroundWindow()
        if not self._user.GetMonitorInfoW(self._user.MonitorFromWindow(handle, 2), ct.byref(info)):
            raise OSError("no monitor")
        r = info.monitor
        return r.left, r.top, r.right, r.bottom

    def grab(self, bounds: Rect | None = None) -> Image.Image | None:
        """These screen pixels with private windows painted black; None when that cannot be guaranteed."""
        dpi = self._user.SetThreadDpiAwarenessContext(ct.c_void_p(-4))
        try:
            bounds = bounds or self.monitor()
            before = self._windows()
            image = ImageGrab.grab(bbox=bounds, all_screens=True)
            after = self._windows()
        except Exception as exc:  # locked desktop, a UAC prompt, a window that closed: no frame
            log.debug("no frame: %s", exc)
            return None
        finally:
            if dpi:
                self._user.SetThreadDpiAwarenessContext(dpi)
        for windows in (before, after) if before != after else (after,):  # one may have moved during the grab
            if (mask := private_mask(windows, bounds)) is not None:
                image.paste((0, 0, 0), mask=mask)
        return image

    def _windows(self) -> list[tuple[Rect, bool, bool]]:
        """Visible windows front to back, as private_mask wants them."""
        found: list[tuple[Rect, bool, bool]] = []
        failed: list[Exception] = []

        @ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        def each(handle, _):
            try:
                if not self._user.IsWindowVisible(handle) or self._user.IsIconic(handle):
                    return True
                cloaked = wt.DWORD()
                ct.windll.dwmapi.DwmGetWindowAttribute(wt.HWND(handle), 14, ct.byref(cloaked), 4)
                style = self._user.GetWindowLongW(handle, -20)
                # Click-through layers (Raven's overlay, game overlays) show nothing of their own to protect.
                if cloaked.value or style & 0x80020 == 0x80020:
                    return True
                affinity = wt.DWORD()  # a window Windows itself leaves out of captures (Raven's notch) is not in the frame
                if self._user.GetWindowDisplayAffinity(wt.HWND(handle), ct.byref(affinity)) and affinity.value == 0x11:
                    return True
                title = ct.create_unicode_buffer(256)
                self._user.GetWindowTextW(handle, title, 256)
                rect = wt.RECT()
                if not self._user.GetWindowRect(handle, ct.byref(rect)):
                    return True
                if self.private(handle, title.value):
                    found.append(((rect.left, rect.top, rect.right, rect.bottom), True, True))
                elif title.value and solid(style, path.name if (path := self._path(handle)) else ""):
                    if not ct.windll.dwmapi.DwmGetWindowAttribute(wt.HWND(handle), 9, ct.byref(rect), ct.sizeof(rect)):
                        found.append(((rect.left, rect.top, rect.right, rect.bottom), False, True))
            except Exception as exc:
                failed.append(exc)
                return False
            return True

        self._user.EnumWindows(each, 0)
        if failed:
            raise failed[0]
        return found

    def private(self, handle: int, title: str) -> bool:
        path = self._path(handle)
        if path is None:  # a program Raven may not identify: private when it shows a real window
            return bool(title)
        return path.name.lower() in self.blocked or bool(SENSITIVE.search(path.stem) or SENSITIVE.search(title))

    def _path(self, handle: int) -> Path | None:
        pid = wt.DWORD()
        self._user.GetWindowThreadProcessId(handle, ct.byref(pid))
        now = time.monotonic()
        cached = self._paths.get(pid.value)
        if cached and now - cached[0] < 5:  # process IDs are reused, so not for long
            return cached[1]
        path = None
        if process := self._kernel.OpenProcess(0x1000, False, pid.value):
            buffer, size = ct.create_unicode_buffer(1024), wt.DWORD(1024)
            if self._kernel.QueryFullProcessImageNameW(process, 0, buffer, ct.byref(size)):
                path = Path(buffer.value)
            self._kernel.CloseHandle(process)
        self._paths[pid.value] = (now, path)
        return path

    # ---- what the model and the app see ------------------------------------------------------------------

    def recent(self, wait: float = 1.0) -> list[tuple[float, bytes]]:
        """Frames since the model's last look (at least two seconds' worth), oldest first."""
        deadline = time.monotonic() + wait
        while not self.frames and time.monotonic() < deadline:
            time.sleep(0.03)
        now = time.monotonic()
        since = min(self.looked_at if self.looked_at is not None else now, now - 2)
        frames = [f for f in list(self.frames) if f[0] >= since]
        self.looked_at = now
        return frames

    def latest(self) -> tuple[float, bytes] | None:
        frames = list(self.frames)
        return frames[-1] if frames else None

    def still(self) -> str | None:
        image = self.grab()
        return base64.b64encode(_jpeg(_fit(image, 1568), 75)).decode("ascii") if image is not None else None

    def sample(self, bounds: Rect) -> Image.Image | None:
        """A small grey picture for checking whether an action changed anything."""
        image = self.grab(bounds)
        return _fit(image, 800).convert("L") if image is not None else None

    def settle(self, bounds: Callable[[], Rect], before: Image.Image | None, *, appear: float = 0.8,
               still: float = 0.0) -> bool:
        """Wait up to ``appear`` seconds for a visible change, then up to ``still`` seconds until the picture rests (a
        page loading). Returns whether anything changed."""
        start = time.monotonic()
        try:
            now = self.sample(bounds())
            while not differs(before, now):
                if time.monotonic() - start > appear:
                    return False
                time.sleep(0.1)
                now = self.sample(bounds())
            deadline = time.monotonic() + still
            while time.monotonic() < deadline:
                time.sleep(0.2)
                newer = self.sample(bounds())
                if moved(now, newer) < RESTING:
                    break
                now = newer
        except Exception:  # the window closed or lost focus: that is a change
            return True
        return True

    def settle_page(self, bounds: Callable[[], Rect], before: Image.Image | None, *, limit: float = 3.5) -> bool:
        """Wait for a page just opened to replace the old picture and then hold still (D096). Before that only the tab
        and the address change, for up to two seconds; between its parts a page rests for up to about a second."""
        start = quiet = time.monotonic()
        shown = False
        try:
            now = self.sample(bounds())  # the address suggestions have closed: that is not the page yet
            changed = moved(before, now) >= RESTING
            while (at := time.monotonic()) - start < limit and at - quiet < (1.2 if shown else 2.2):
                time.sleep(0.1)
                newer = self.sample(bounds())
                share = moved(now, newer)
                if share >= RESTING:
                    quiet, changed = time.monotonic(), True
                shown = shown or share >= 5
                now = newer
        except Exception:  # the window closed or lost focus: that is a change
            return True
        return changed


def key_frames(frames: list[tuple[float, bytes]], most: int = 12) -> list[tuple[float, bytes]]:
    """The moments worth watching: repeats of an unchanged screen dropped, then at most ``most`` spread over the rest.
    Measured with Gemini 3.1 Flash-Lite: 24 frames took 3-7 s per call, 12 about 1-3 s, a lone still about 2 s."""
    moving = [f for i, f in enumerate(frames) if i == 0 or f[1] != frames[i - 1][1]]
    if len(moving) <= most:
        return moving
    return [moving[round(i * (len(moving) - 1) / (most - 1))] for i in range(most)]


def clip(frames: list[tuple[float, bytes]]) -> str | None:
    """These frames as a base64 MP4 at FPS, or None without ffmpeg."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None or len(frames) < 2:
        return None
    size = Image.open(io.BytesIO(frames[-1][1])).size
    same = [f for _, f in frames if Image.open(io.BytesIO(f)).size == size]  # Raven moved to another monitor
    try:
        proc = subprocess.run(
            [ffmpeg, "-nostdin", "-loglevel", "error", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(FPS),
             "-i", "-", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
             "-movflags", "frag_keyframe+empty_moov", "-f", "mp4", "-"],
            input=b"".join(same), capture_output=True, timeout=10, creationflags=0x08000000)
    except (OSError, subprocess.SubprocessError):
        return None
    return base64.b64encode(proc.stdout).decode("ascii") if proc.returncode == 0 and proc.stdout else None


def _fit(image: Image.Image, longest: int) -> Image.Image:
    scale = min(1.0, longest / max(image.size))
    size = tuple(max(2, round(n * scale) // 2 * 2) for n in image.size)  # even, as H.264 needs
    return image.convert("RGB").resize(size, Image.BILINEAR if scale < 1 else Image.NEAREST)


def _jpeg(image: Image.Image, quality: int) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()
