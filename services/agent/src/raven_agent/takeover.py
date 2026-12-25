"""User takeover during a desktop task: the user's own mouse or keyboard pauses Raven; Escape twice stops it.

Low-level hooks see every physical input. Raven's SendInput events carry the injected flag and SetCursorPos never
reaches the hook (both checked live on Windows 11, 2026-12-17), so only the user's input counts.

Raven's notch at the top of the screen is the exception (D084): going to it, using it and leaving it is not a takeover.
"""

from __future__ import annotations

import ctypes as ct
import math
import threading
import time
from ctypes import wintypes as wt
from typing import Callable

MOVE_PX = 60  # small desk bumps are not a takeover
GESTURE_S = 0.5  # after a rest this long the next move is measured afresh, so bumps do not add up over a task
START_S = 1.5  # time to leave the button that started or resumed the task
QUIET_KEYS = set(range(0xAD, 0xB8))  # volume and media keys reach no app
DOUBLE_ESC_S = 0.6
APPROACH_S = 1.2  # time to reach the notch once the pointer clearly heads for it
LEAVE_S = 0.8  # time to move away from it again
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

    def report(self, rect: tuple[int, int, int, int] | None, is_open: bool) -> None:
        self.rect, self.open, self.seen = rect, bool(rect) and is_open, time.monotonic()

    def alive(self) -> bool:
        return self.rect is not None and time.monotonic() - self.seen < NOTCH_ALIVE_S

    def has(self, x: int, y: int) -> bool:
        if not self.alive():
            return False
        left, top, right, bottom = self.rect
        return left <= x < right and top <= y < bottom

    def covers(self, x: int, y: int) -> bool:
        return self.open and self.has(x, y)

    def heading(self, origin: tuple[int, int], x: int, y: int) -> bool:
        """Is a move from ``origin`` to (x, y) on its way to the notch: within about 25 degrees, and not past it?"""
        if not self.alive():
            return False
        left, top, right, bottom = self.rect
        ox, oy = origin
        tx, ty = min(max(ox, left), right) - ox, min(max(oy, top), bottom) - oy
        vx, vy = x - ox, y - oy
        target, moved = math.hypot(tx, ty), math.hypot(vx, vy)
        return bool(target and moved) and moved <= target + 60 and (tx * vx + ty * vy) / (target * moved) >= 0.9


notch = Notch()


def _later(seconds: float, then: Callable[[], None]) -> None:
    timer = threading.Timer(seconds, then)
    timer.daemon = True
    timer.start()


class Rules:
    """Decides from physical input events; separate from the hooks so it can be tested without Windows input."""

    def __init__(self, on_pause: Callable[[], None], on_stop: Callable[[], None], *, area: Notch = notch,
                 later: Callable[[float, Callable[[], None]], None] = _later) -> None:
        self.on_pause, self.on_stop = on_pause, on_stop
        self.area, self.later = area, later
        self.in_notch = False
        self.free_until = -1.0
        self.approach: float | None = None
        self.origin: tuple[int, int] | None = None
        self.last_esc = -1.0
        self.paused = self.stopped = False
        self.moved = -1.0

    def begin(self, now: float) -> None:
        self.free_until = now + START_S

    def button(self, x: int, y: int) -> None:
        """Button down or scroll, even if the pointer did not move."""
        if not self.area.has(x, y):
            self._pause()

    def mouse(self, x: int, y: int, injected: bool, now: float | None = None) -> None:
        if injected:
            return
        now = time.monotonic() if now is None else now
        if self.area.has(x, y):
            self.in_notch, self.approach = True, None
            return
        if self.in_notch:
            self.in_notch, self.free_until = False, now + LEAVE_S
        if now < self.free_until:
            self.origin, self.moved = (x, y), now
            return
        rested, self.moved = now - self.moved > GESTURE_S, now
        if self.origin is None or rested:  # also right after Raven moved the pointer itself
            self.origin = (x, y)
        elif abs(x - self.origin[0]) + abs(y - self.origin[1]) > MOVE_PX:
            if not self._approaching(x, y, now):
                self._pause()

    def _approaching(self, x: int, y: int, now: float) -> bool:
        if not self.area.heading(self.origin, x, y):
            return False
        if self.approach is None:
            self.approach = now
            self.later(APPROACH_S, lambda: self._pause() if self.approach == now else None)  # stopped short of it
        return now - self.approach <= APPROACH_S

    def key(self, vk: int, injected: bool, now: float) -> None:
        if injected or self.stopped or vk in QUIET_KEYS:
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
    rules.begin(time.monotonic())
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
            if message in (0x201, 0x204, 0x207, 0x20A, 0x20B, 0x20E) and not event.flags & 0x01:
                rules.button(event.pt.x, event.pt.y)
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
    def unwatch() -> None:
        def quit_hook():
            user.PostThreadMessageW(thread_id[0], 0x0012, 0, 0)  # WM_QUIT

        # An in-flight model call can pause before the second Escape reaches this hook.
        remaining = rules.last_esc + DOUBLE_ESC_S - time.monotonic()
        if rules.paused and not rules.stopped and remaining > 0:
            timer = threading.Timer(remaining, quit_hook)
            timer.daemon = True
            timer.start()
        else:
            quit_hook()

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
