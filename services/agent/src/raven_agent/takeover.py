"""Taking control back during a desktop task: Escape twice stops Raven, and nothing else of the user's does (D101).

A low-level hook sees every physical input. Raven's SendInput events carry the injected flag (checked live on Windows 11,
2026-12-17), so only the user's own Escape counts. The mouse is watched only to know whether they are using Raven's notch.
"""

from __future__ import annotations

import ctypes as ct
import threading
import time
from ctypes import wintypes as wt
from typing import Callable

DOUBLE_ESC_S = 0.6
NOTCH_REST_S = 1.5  # a pointer this long at rest in the notch no longer holds it open while Raven works
NOTCH_ALIVE_S = 5.0  # the app reports the notch every 2 s


class _Mouse(ct.Structure):
    _fields_ = [("pt", wt.POINT), ("data", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD), ("info", ct.c_size_t)]


class _Key(ct.Structure):
    _fields_ = [("vk", wt.DWORD), ("scan", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD), ("info", ct.c_size_t)]


_PROC = ct.WINFUNCTYPE(ct.c_ssize_t, ct.c_int, wt.WPARAM, wt.LPARAM)


class Notch:
    """Where Raven's notch is, in physical screen pixels, as the app last reported it."""

    def __init__(self) -> None:
        self.rect: tuple[int, int, int, int] | None = None  # left, top, right, bottom
        self.open = False  # it takes the mouse now; otherwise clicks pass through it
        self.seen = -NOTCH_ALIVE_S
        self.touched = -NOTCH_ALIVE_S  # when the user's own mouse last moved in it
        self.watching = False  # can Raven tell the user's mouse from its own right now?

    def report(self, rect: tuple[int, int, int, int] | None, is_open: bool) -> None:
        self.rect, self.open, self.seen = rect, bool(rect) and is_open, time.monotonic()

    def in_use(self) -> bool | None:
        """Is the user's own mouse at work in it? A pointer left resting there must not hold Raven up, and Raven's own
        pointer passing under it must not open it. None when nobody watches the mouse."""
        return time.monotonic() - self.touched < NOTCH_REST_S if self.watching else None

    def alive(self) -> bool:
        return self.rect is not None and time.monotonic() - self.seen < NOTCH_ALIVE_S

    def has(self, x: int, y: int) -> bool:
        if not self.alive():
            return False
        left, top, right, bottom = self.rect
        return left <= x < right and top <= y < bottom

    def covers(self, x: int, y: int) -> bool:
        return self.open and self.has(x, y)


notch = Notch()


class Rules:
    """Decides from physical input events; separate from the hooks so it can be tested without Windows input."""

    def __init__(self, on_stop: Callable[[], None], *, area: Notch = notch) -> None:
        self.on_stop, self.area = on_stop, area
        self.last_esc = -1.0
        self.stopped = False

    def mouse(self, x: int, y: int, injected: bool, now: float | None = None) -> None:
        if not injected and self.area.has(x, y):
            self.area.touched = time.monotonic() if now is None else now

    def key(self, vk: int, injected: bool, now: float) -> None:
        if injected or self.stopped:
            return
        if vk == 0x1B and now - self.last_esc <= DOUBLE_ESC_S:
            self.stopped = True
            self.on_stop()
            return
        self.last_esc = now if vk == 0x1B else -1.0


def watch(on_stop: Callable[[], None]) -> Callable[[], None]:
    """Start watching; returns a function that stops it. ``on_stop`` runs on the hook thread and must be thread-safe."""
    rules = Rules(on_stop)
    user, kernel = ct.windll.user32, ct.windll.kernel32
    user.SetWindowsHookExW.argtypes = [ct.c_int, _PROC, ct.c_void_p, wt.DWORD]
    user.SetWindowsHookExW.restype = ct.c_void_p
    user.CallNextHookEx.argtypes = [ct.c_void_p, ct.c_int, wt.WPARAM, wt.LPARAM]
    user.CallNextHookEx.restype = ct.c_ssize_t
    user.UnhookWindowsHookEx.argtypes = [ct.c_void_p]

    @_PROC
    def mouse(code, message, data):
        if code == 0:
            event = _Mouse.from_address(data)
            rules.mouse(event.pt.x, event.pt.y, bool(event.flags & 0x01))  # LLMHF_INJECTED
        return user.CallNextHookEx(None, code, message, data)

    @_PROC
    def keyboard(code, message, data):
        if code == 0 and message in (0x100, 0x104):  # key down, system key down
            event = _Key.from_address(data)
            rules.key(event.vk, bool(event.flags & 0x10), time.monotonic())  # LLKHF_INJECTED
        return user.CallNextHookEx(None, code, message, data)

    thread_id = [0]
    ready = threading.Event()

    def run() -> None:
        thread_id[0] = kernel.GetCurrentThreadId()
        hooks = [user.SetWindowsHookExW(14, mouse, None, 0), user.SetWindowsHookExW(13, keyboard, None, 0)]
        notch.watching = bool(hooks[0])
        ready.set()
        msg = wt.MSG()
        while user.GetMessageW(ct.byref(msg), None, 0, 0) > 0:  # low-level hooks need this thread's message loop
            pass
        notch.watching = False
        for hook in hooks:
            if hook:
                user.UnhookWindowsHookEx(hook)

    threading.Thread(target=run, name="raven-takeover", daemon=True).start()
    ready.wait(2)

    def unwatch() -> None:
        user.PostThreadMessageW(thread_id[0], 0x0012, 0, 0)  # WM_QUIT

    return unwatch


def front_fills_screen() -> bool | None:
    """Is the app in front maximised or full screen on the main display? None when that app is Raven itself."""
    user = ct.windll.user32
    user.GetForegroundWindow.restype = ct.c_void_p
    user.MonitorFromWindow.restype = ct.c_void_p
    handle = ct.c_void_p(user.GetForegroundWindow())
    if not handle:
        return None
    name = ct.create_unicode_buffer(64)
    user.GetClassNameW(handle, name, 64)
    if name.value in ("Progman", "WorkerW", "Shell_TrayWnd"):
        return False  # the desktop itself
    if name.value == "Chrome_WidgetWin_1":  # Electron, but also Chrome: only Raven's own windows are skipped
        title = ct.create_unicode_buffer(16)
        user.GetWindowTextW(handle, title, 16)
        if title.value in ("Raven", "Raven notch"):
            return None
    if user.MonitorFromWindow(handle, 2) != user.MonitorFromWindow(None, 1):
        return False  # another display
    if user.IsZoomed(handle):
        return True
    rect = wt.RECT()
    user.GetWindowRect(handle, ct.byref(rect))
    # GetSystemMetrics(0/1) and GetWindowRect are in the same units for this thread, whatever its DPI awareness.
    return rect.left <= 0 and rect.top <= 0 and rect.right >= user.GetSystemMetrics(0) and rect.bottom >= user.GetSystemMetrics(1)
