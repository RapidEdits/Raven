"""User takeover during a desktop task: the user's own mouse or keyboard pauses Raven; Escape twice stops it.

Low-level hooks see every physical input. Raven's SendInput events carry the injected flag and SetCursorPos never
reaches the hook (both checked live on Windows 11, 2026-12-17), so only the user's input counts.
"""

from __future__ import annotations

import ctypes as ct
import threading
import time
from ctypes import wintypes as wt
from typing import Callable

MOVE_PX = 25  # small desk bumps are not a takeover
DOUBLE_ESC_S = 0.6


class _Mouse(ct.Structure):
    _fields_ = [("pt", wt.POINT), ("data", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD), ("info", ct.c_size_t)]


class _Key(ct.Structure):
    _fields_ = [("vk", wt.DWORD), ("scan", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD), ("info", ct.c_size_t)]


_PROC = ct.WINFUNCTYPE(ct.c_ssize_t, ct.c_int, wt.WPARAM, wt.LPARAM)


class Rules:
    """Decides from physical input events; separate from the hooks so it can be tested without Windows input."""

    def __init__(self, on_pause: Callable[[], None], on_stop: Callable[[], None]) -> None:
        self.on_pause, self.on_stop = on_pause, on_stop
        self.origin: tuple[int, int] | None = None
        self.last_esc = -1.0
        self.paused = self.stopped = False

    def mouse(self, x: int, y: int, injected: bool) -> None:
        if injected:
            return
        if self.origin is None:
            self.origin = (x, y)
        elif abs(x - self.origin[0]) + abs(y - self.origin[1]) > MOVE_PX:
            self._pause()

    def key(self, vk: int, injected: bool, now: float) -> None:
        if injected or self.stopped:
            return
        if vk == 0x1B and now - self.last_esc <= DOUBLE_ESC_S:
            self.stopped = True
            self.on_stop()
            return
        self.last_esc = now if vk == 0x1B else -1.0
        self._pause()

    def _pause(self) -> None:
        if not self.paused:
            self.paused = True
            self.on_pause()


def watch(on_pause: Callable[[], None], on_stop: Callable[[], None]) -> Callable[[], None]:
    """Start watching; returns a function that stops it. Callbacks run on the hook thread and must be thread-safe."""
    rules = Rules(on_pause, on_stop)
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
        ready.set()
        msg = wt.MSG()
        while user.GetMessageW(ct.byref(msg), None, 0, 0) > 0:  # low-level hooks need this thread's message loop
            pass
        for hook in hooks:
            if hook:
                user.UnhookWindowsHookEx(hook)

    threading.Thread(target=run, name="raven-takeover", daemon=True).start()
    ready.wait(2)
    return lambda: user.PostThreadMessageW(thread_id[0], 0x0012, 0, 0)  # WM_QUIT
