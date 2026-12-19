"""Skydive takeover cursor: while Raven drives the PC, the Windows pointer becomes Raven's arrow.

``take()`` swaps the common system cursors for an anti-aliased Raven arrow drawn here (no image files); ``release()``
reloads the user's own cursor scheme. The service also restores at startup and exit, so a crash during a task never
leaves the user with Raven's pointer for long. Both are safe from any thread and safe to call twice.
"""

from __future__ import annotations

import atexit
import ctypes as ct
import sys
import threading
from ctypes import wintypes as wt

ACCENT = (255, 159, 28)   # the overlay's orange
EDGE = (22, 24, 29)       # the overlay's dark note colour
# The pointer's outline on a 32-unit grid, tip at (2, 2) so the rims fit: a classic arrow, slightly shorter tail.
ARROW = [(2, 2), (2, 24), (7.5, 19), (11, 27.5), (14.6, 26), (11.2, 17.8), (18.5, 17.8)]
TIP = 2
REPLACED = (32512, 32513, 32514, 32515, 32649, 32650)  # normal, text, busy, cross, link, working in background
SPI_SETCURSORS = 0x57

_lock = threading.Lock()
_taken = False


class _IconInfo(ct.Structure):
    _fields_ = [("fIcon", wt.BOOL), ("xHotspot", wt.DWORD), ("yHotspot", wt.DWORD),
                ("hbmMask", wt.HBITMAP), ("hbmColor", wt.HBITMAP)]


def image(size: int):
    """The Raven arrow as an RGBA image of ``size`` pixels, drawn 4x larger and scaled down for smooth edges."""
    from PIL import Image, ImageDraw
    big = size * 4
    unit = big / 32
    canvas = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    points = [(x * unit, y * unit) for x, y in ARROW]
    ring = points + points[:2]
    draw.line(ring, fill=(255, 255, 255, 210), width=round(3.4 * unit), joint="curve")  # light rim: visible on dark apps
    draw.polygon(points, fill=ACCENT + (255,))
    draw.line(ring, fill=EDGE + (255,), width=round(1.7 * unit), joint="curve")  # even dark edge: visible on light apps
    draw.ellipse([4.6 * unit, 12.2 * unit, 6.8 * unit, 14.4 * unit], fill=EDGE + (255,))  # Raven's eye, a quiet mark
    return canvas.resize((size, size), Image.LANCZOS)


def _size(user) -> int:
    """The pointer size Windows uses on the primary monitor (32 at 100% scaling, larger above it)."""
    previous = user.SetThreadDpiAwarenessContext(ct.c_void_p(-4))
    try:
        return max(32, min(128, user.GetSystemMetrics(13)))  # SM_CXCURSOR
    finally:
        if previous:
            user.SetThreadDpiAwarenessContext(ct.c_void_p(previous))


def _cursor(user, gdi, size: int):
    """A 32-bit alpha cursor handle from the drawn arrow; the hotspot is the arrow's tip."""
    class Header(ct.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                    ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                    ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                    ("biClrImportant", wt.DWORD)]

    pixels = image(size).tobytes("raw", "BGRA")
    header = Header(ct.sizeof(Header), size, -size, 1, 32, 0, 0, 0, 0, 0, 0)  # negative height: top-down rows
    bits = ct.c_void_p()
    gdi.CreateDIBSection.restype = wt.HBITMAP
    gdi.CreateDIBSection.argtypes = [wt.HDC, ct.c_void_p, wt.UINT, ct.POINTER(ct.c_void_p), wt.HANDLE, wt.DWORD]
    color = gdi.CreateDIBSection(None, ct.byref(header), 0, ct.byref(bits), None, 0)
    ct.memmove(bits, pixels, len(pixels))
    gdi.CreateBitmap.restype = wt.HBITMAP
    mask = gdi.CreateBitmap(size, size, 1, 1, None)
    hotspot = round(TIP * size / 32)
    user.CreateIconIndirect.restype = wt.HICON
    handle = user.CreateIconIndirect(ct.byref(_IconInfo(False, hotspot, hotspot, mask, color)))
    gdi.DeleteObject(mask)
    gdi.DeleteObject(color)
    return handle


def take() -> bool:
    """Show Raven's pointer everywhere. Returns False (and changes nothing) where it cannot."""
    global _taken
    if sys.platform != "win32":
        return False
    user, gdi = ct.windll.user32, ct.windll.gdi32
    user.SetThreadDpiAwarenessContext.restype = ct.c_void_p
    user.SetThreadDpiAwarenessContext.argtypes = [ct.c_void_p]
    user.CopyIcon.restype = wt.HICON
    user.CopyIcon.argtypes = [wt.HICON]
    user.SetSystemCursor.argtypes = [wt.HICON, wt.DWORD]
    user.DestroyIcon.argtypes = [wt.HICON]
    with _lock:
        if _taken:
            return True
        try:
            source = _cursor(user, gdi, _size(user))
        except Exception:
            return False
        if not source:
            return False
        _taken = True
        for shape in REPLACED:
            user.SetSystemCursor(user.CopyIcon(source), shape)  # Windows owns (and later frees) each copy
        user.DestroyIcon(source)
        return True


def release(force: bool = False) -> None:
    """Give the user their own pointer back (their cursor scheme, reloaded from settings)."""
    global _taken
    if sys.platform != "win32":
        return
    with _lock:
        if _taken or force:
            _taken = False
            ct.windll.user32.SystemParametersInfoW(SPI_SETCURSORS, 0, None, 0)


def taken() -> bool:
    return _taken


atexit.register(release)
