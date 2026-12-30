"""The light around Raven's pointer: a soft glow that trails a moving pointer, gathers when it presses and ripples on a click.

One small click-through window with real transparency (UpdateLayeredWindow), so its edges are soft on any app; the
teach overlay's colour-key window can only draw hard ones. ``frame`` is pure drawing; the rest moves the window.
"""

from __future__ import annotations

import ctypes as ct
import logging
import math
import sys
import threading
import time
from ctypes import wintypes as wt

import numpy as np

log = logging.getLogger("raven.aura")
HALF = 120  # half the window's side at 100% scaling: room for the trail and the ripple
BODY = 9.0  # the arrow's middle, right of and below its tip
RADIUS = 21.0
TRAIL = 74.0  # the longest trail
RIPPLE_S = 0.5
FADE_S = 0.2
EX_STYLE = 0x08000000 | 0x00080000 | 0x00000080 | 0x00000020 | 0x00000008  # NOACTIVATE LAYERED TOOLWINDOW TRANSPARENT TOPMOST


def frame(scale: float = 1.0, *, lag: tuple[float, float] = (0.0, 0.0), press: float = 0.0, breath: float = 0.0,
          show: float = 1.0, ripples: tuple[tuple[float, float, float], ...] = ()) -> np.ndarray:
    """One picture as premultiplied BGRA, the pointer's tip in the middle. ``lag`` is how far the light is behind the
    pointer; ``press``, ``breath`` and ``show`` run 0-1; each ripple is (x, y, age 0-1) relative to the tip."""
    side = round(HALF * scale) * 2
    axis = (np.arange(side, dtype=np.float32) - side / 2 + 0.5) / scale
    x, y = axis[None, :] - BODY, axis[:, None] - BODY
    length2 = lag[0] ** 2 + lag[1] ** 2
    # u: 1 at the pointer, 0 at the end of the trail. The light narrows and fades towards the end.
    u = np.clip(1 - (x * lag[0] + y * lag[1]) / length2, 0, 1) if length2 > 1 else np.float32(1)
    away2 = (x - lag[0] * (1 - u)) ** 2 + (y - lag[1] * (1 - u)) ** 2
    radius = RADIUS * (1 - 0.28 * press + 0.10 * breath) * (1 + 0.5 * (1 - show)) * (0.35 + 0.65 * u)
    near = np.exp(-away2 / radius ** 2)
    light = near * (0.50 + 0.22 * press + 0.08 * breath) * (0.04 + 0.96 * u ** 1.4)
    for rx, ry, age in ripples:
        if 0 <= age < 1:
            grown = 1 - (1 - age) ** 3
            off = np.hypot(axis[None, :] - rx, axis[:, None] - ry) - (5 + 25 * grown)
            light = np.maximum(light, np.exp(-(off / (2.6 - 1.2 * grown)) ** 2) * 0.95 * (1 - age) ** 1.5)
    light = np.clip(light * show, 0, 1)
    out = np.empty((side, side, 4), dtype=np.uint8)
    core = np.clip(near, 0, 1)  # paler in the middle, Raven's orange outside
    for channel, (edge, middle) in enumerate(((22, 96), (142, 190), (255, 255))):  # B, G, R
        out[..., channel] = light * (edge + (middle - edge) * core)
    out[..., 3] = light * 255
    return out


class _Blend(ct.Structure):
    _fields_ = [("op", ct.c_byte), ("flags", ct.c_byte), ("alpha", ct.c_ubyte), ("format", ct.c_byte)]


class _Class(ct.Structure):
    _fields_ = [("style", wt.UINT), ("proc", ct.c_void_p), ("clsExtra", ct.c_int), ("wndExtra", ct.c_int),
                ("instance", wt.HINSTANCE), ("icon", wt.HICON), ("cursor", wt.HANDLE), ("brush", wt.HBRUSH),
                ("menu", wt.LPCWSTR), ("name", wt.LPCWSTR)]


class _Header(ct.Structure):
    _fields_ = [("size", wt.DWORD), ("width", wt.LONG), ("height", wt.LONG), ("planes", wt.WORD), ("bits", wt.WORD),
                ("compression", wt.DWORD), ("image", wt.DWORD), ("xppm", wt.LONG), ("yppm", wt.LONG),
                ("used", wt.DWORD), ("important", wt.DWORD)]


_lock = threading.Lock()
_wake = threading.Event()
_thread: threading.Thread | None = None
_on = False
_pressed = False
_hidden_until = 0.0
_clicks: list[tuple[int, int, float]] = []
capture_safe = True  # does Windows leave the light out of captures?


def _run() -> None:
    try:
        _loop()
    except Exception:  # decoration only: the task goes on without it
        log.exception("The pointer's light stopped")


def _loop() -> None:
    global capture_safe
    user, gdi, kernel = ct.WinDLL("user32"), ct.WinDLL("gdi32"), ct.WinDLL("kernel32")
    handle = ct.c_void_p
    for function, result, arguments in (
            (kernel.GetModuleHandleW, handle, [wt.LPCWSTR]),
            (user.SetThreadDpiAwarenessContext, handle, [handle]),
            (user.CreateWindowExW, handle, [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, *[ct.c_int] * 4, *[handle] * 4]),
            (user.SetWindowDisplayAffinity, wt.BOOL, [handle, wt.DWORD]),
            (user.ShowWindow, wt.BOOL, [handle, ct.c_int]),
            (user.SetWindowPos, wt.BOOL, [handle, handle, *[ct.c_int] * 4, wt.UINT]),
            (user.GetDC, handle, [handle]),
            (user.UpdateLayeredWindow, wt.BOOL, [handle, handle, handle, handle, handle, handle, wt.DWORD, handle, wt.DWORD]),
            (gdi.CreateCompatibleDC, handle, [handle]),
            (gdi.CreateDIBSection, handle, [handle, handle, wt.UINT, handle, handle, wt.DWORD]),
            (gdi.SelectObject, handle, [handle, handle])):
        function.restype, function.argtypes = result, arguments
    user.SetThreadDpiAwarenessContext(handle(-4))  # physical pixels, as UI Automation and the pointer use
    module = kernel.GetModuleHandleW(None)
    known = _Class(proc=ct.cast(user.DefWindowProcW, handle).value, instance=module, name="RavenAura")
    user.RegisterClassW(ct.byref(known))
    window = user.CreateWindowExW(EX_STYLE, "RavenAura", None, 0x80000000, 0, 0, 1, 1, None, None, module, None)
    if not window:
        raise OSError("Windows did not create the window")
    capture_safe = bool(user.SetWindowDisplayAffinity(window, 0x11))
    scale = max(1.0, min(4.0, user.GetSystemMetrics(13) / 32))  # grows with the pointer itself
    side = round(HALF * scale) * 2
    header = _Header(ct.sizeof(_Header), side, -side, 1, 32)
    bits, screen = handle(), user.GetDC(None)
    memory = gdi.CreateCompatibleDC(screen)
    gdi.SelectObject(memory, gdi.CreateDIBSection(memory, ct.byref(header), 0, ct.byref(bits), None, 0))
    size, zero, blend = wt.SIZE(side, side), wt.POINT(0, 0), _Blend(0, 0, 255, 1)  # AC_SRC_OVER, AC_SRC_ALPHA
    motion = ct.c_int(1)
    message, at = wt.MSG(), wt.POINT()
    light: list[float] | None = None  # where the light is; it follows the pointer
    show = press = 0.0
    visible = False
    before = time.monotonic()
    while True:
        while user.PeekMessageW(ct.byref(message), None, 0, 0, 1):
            user.DispatchMessageW(ct.byref(message))
        now = time.monotonic()
        step, before = min(0.05, now - before), now
        wanted = _on and now >= _hidden_until and bool(user.GetCursorPos(ct.byref(at)))
        if not wanted and now < _hidden_until:
            show = 0.0  # a picture is about to be taken: gone at once
        show = min(1.0, show + step / FADE_S) if wanted else max(0.0, show - step / FADE_S)
        if show <= 0:
            if visible:
                user.ShowWindow(window, 0)
                visible, light = False, None
            _wake.wait(0.25 if _on else 1.0)
            _wake.clear()
            continue
        if light is None:
            light = [at.x, at.y]
            user.SystemParametersInfoW(0x1042, 0, ct.byref(motion), 0)  # Windows' own reduce-motion setting
        follow = 1 - math.exp(-step / 0.055)
        light = [light[0] + (at.x - light[0]) * follow, light[1] + (at.y - light[1]) * follow]
        press += ((1.0 if _pressed else 0.0) - press) * (1 - math.exp(-step / 0.05))
        lag = ((light[0] - at.x) / scale, (light[1] - at.y) / scale)
        if (far := math.hypot(*lag)) > TRAIL:
            lag = (lag[0] * TRAIL / far, lag[1] * TRAIL / far)
        _clicks[:] = [c for c in list(_clicks) if now - c[2] < RIPPLE_S]
        still = not motion.value
        picture = frame(scale, lag=(0.0, 0.0) if still else lag, press=press, show=show,
                        breath=0.0 if still else 0.5 - 0.5 * math.cos(now * 2 * math.pi / 2.8),
                        ripples=tuple(((cx - at.x) / scale, (cy - at.y) / scale, 0.45 if still else (now - born) / RIPPLE_S)
                                      for cx, cy, born in _clicks))
        ct.memmove(bits, picture.ctypes.data, picture.nbytes)
        corner = wt.POINT(at.x - side // 2, at.y - side // 2)
        user.UpdateLayeredWindow(window, screen, ct.byref(corner), ct.byref(size), memory, ct.byref(zero), 0, ct.byref(blend), 2)
        if not visible:
            user.ShowWindow(window, 4)  # SW_SHOWNOACTIVATE: never takes focus from the user's app
            user.SetWindowPos(window, handle(-1), 0, 0, 0, 0, 0x0013)  # topmost; keep place and size, no activation
            visible = True
        resting = far < 0.5 and not _clicks and show >= 1
        time.sleep(0.033 if resting else 0.012)


def driving(on: bool) -> None:
    global _on, _pressed, _thread
    if sys.platform != "win32":
        return
    with _lock:
        _on, _pressed = on, False
        if on and (_thread is None or not _thread.is_alive()):
            _thread = threading.Thread(target=_run, name="raven-aura", daemon=True)
            _thread.start()
    _wake.set()


def lit() -> bool:
    return _on and _thread is not None and _thread.is_alive()


def press(down: bool) -> None:
    """The button is held (a drag, a brush stroke): the light gathers at the pointer."""
    global _pressed
    _pressed = down


def ripple(x: int, y: int) -> None:
    _clicks.append((x, y, time.monotonic()))


def hide(seconds: float) -> None:
    global _hidden_until
    _hidden_until = time.monotonic() + seconds
