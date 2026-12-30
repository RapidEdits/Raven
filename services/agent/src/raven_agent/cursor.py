"""Skydive takeover cursor: while Raven drives the PC, the Windows pointer becomes Raven's arrow.

``take()`` swaps the common system cursors for an anti-aliased Raven arrow drawn here (no image files); ``release()``
reloads the user's own cursor scheme. The service also restores at startup and exit, so a crash during a task never
leaves the user with Raven's pointer for long. Both are safe from any thread and safe to call twice.
"""

from __future__ import annotations

import atexit
import ctypes as ct
import logging
import sys
import threading
from ctypes import wintypes as wt

INK, ORANGE = (23, 19, 15), (250, 134, 16)  # D100: near black, with a dot in Raven's orange
DOT = (25.0, 25.0, 3.8)  # middle and radius, on the same grid as the arrow; its white rim is 1.4 wide
# A stubby rounded arrowhead without a tail, on a 32-unit grid. The rim is drawn around it, so its tip ends near (2, 2).
ARROW = [(5.2, 5.2), (25.2, 12.4), (15.6, 15.6), (12.4, 25.2)]
TIP = 3
REPLACED = (32512, 32513, 32514, 32515, 32649, 32650)  # normal, text, busy, cross, link, working in background
SPI_SETCURSORS = 0x57

log = logging.getLogger("raven.cursor")
_lock = threading.Lock()
_taken = False


class _IconInfo(ct.Structure):
    _fields_ = [("fIcon", wt.BOOL), ("xHotspot", wt.DWORD), ("yHotspot", wt.DWORD),
                ("hbmMask", wt.HBITMAP), ("hbmColor", wt.HBITMAP)]


def image(size: int):
    """The Raven arrow as an RGBA image of ``size`` pixels, drawn 8x larger and scaled down for smooth edges."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    big = size * 8
    unit = big / 32

    def shape(grow: float, down: float = 0.0):
        """The arrow as a mask, ``grow`` units fatter all round: a round brush along the outline rounds every corner."""
        mask = Image.new("L", (big, big), 0)
        draw = ImageDraw.Draw(mask)
        points = [(x * unit, (y + down) * unit) for x, y in ARROW]
        draw.polygon(points, fill=255)
        draw.line([*points, points[0]], fill=255, width=round(2 * grow * unit))
        for x, y in points:
            draw.ellipse([x - grow * unit, y - grow * unit, x + grow * unit, y + grow * unit], fill=255)
        return mask

    def dot(grow: float, down: float = 0.0):
        x, y, radius = DOT[0] * unit, (DOT[1] + down) * unit, (DOT[2] + grow) * unit
        mask = Image.new("L", (big, big), 0)
        ImageDraw.Draw(mask).ellipse([x - radius, y - radius, x + radius, y + radius], fill=255)
        return mask

    canvas = Image.new("RGBA", (big, big), (40, 22, 4, 0))
    shadow = ImageChops.lighter(shape(2.6, down=1.0), dot(1.0, down=1.0)).filter(ImageFilter.GaussianBlur(1.1 * unit)).point(lambda a: a * 95 // 255)
    canvas.putalpha(shadow)  # lifts the white rim off white pages
    white, clear = (Image.new("RGBA", canvas.size, (255, 255, 255, a)) for a in (255, 0))
    for rim, colour, mask in ((shape(3.0), INK, shape(1.5)), (dot(1.4), ORANGE, dot(0))):
        canvas.alpha_composite(Image.composite(white, clear, rim))
        canvas.paste(Image.new("RGB", canvas.size, colour), mask=mask)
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
    gdi.DeleteObject.argtypes = [ct.c_void_p]  # handles often do not fit the plain int ctypes assumes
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
            log.exception("Raven's pointer could not be made; the user's own stays on")
            return False
        if not source:
            log.warning("Windows did not make Raven's pointer; the user's own stays on")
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
