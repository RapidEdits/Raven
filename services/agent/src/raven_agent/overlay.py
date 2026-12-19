"""Skydive-style teach overlay: a click-through, never-activated window above every app.

It circles a control with a short note, or marks the point Raven just clicked. Coordinates are physical screen
pixels, the same ones UI Automation reports, so the drawing thread is made per-monitor DPI aware.
"""

from __future__ import annotations

import ctypes as ct
import queue
import threading
import time
import tkinter as tk
from ctypes import wintypes

KEY = "#010203"  # drawn in this colour = fully transparent
ACCENT = "#ff9f1c"
WS_EX = 0x08000000 | 0x00080000 | 0x00000080 | 0x00000020 | 0x00000008  # NOACTIVATE LAYERED TOOLWINDOW TRANSPARENT TOPMOST

_commands: queue.Queue = queue.Queue()
_ready = threading.Event()
_hwnd = 0
_lock = threading.Lock()
_thread: threading.Thread | None = None


def _run() -> None:
    global _hwnd
    user = ct.windll.user32
    user.GetForegroundWindow.restype = ct.c_void_p
    previous = user.GetForegroundWindow()
    user.SetThreadDpiAwarenessContext(ct.c_void_p(-4))  # before Tk creates its window
    x, y, w, h = (user.GetSystemMetrics(i) for i in (76, 77, 78, 79))  # the whole virtual desktop
    root = tk.Tk()
    root.withdraw()
    root.overrideredirect(True)
    root.geometry(f"{w}x{h}+{x}+{y}")
    root.attributes("-topmost", True, "-transparentcolor", KEY)
    canvas = tk.Canvas(root, bg=KEY, highlightthickness=0, width=w, height=h)
    canvas.pack()
    root.update_idletasks()
    _hwnd = user.GetAncestor(root.winfo_id(), 2) or root.winfo_id()  # GA_ROOT
    user.SetWindowLongW(_hwnd, -20, user.GetWindowLongW(_hwnd, -20) | WS_EX)
    user.ShowWindow(_hwnd, 4)  # SW_SHOWNOACTIVATE: showing must never take focus from the user's app
    user.SetWindowPos(_hwnd, -1, x, y, w, h, 0x0010)  # HWND_TOPMOST, SWP_NOACTIVATE
    root.update()
    # Tk activates its window once at creation whatever the styles; give the user's app its focus straight back.
    if previous and user.GetForegroundWindow() != previous:
        user.SetForegroundWindow(ct.c_void_p(previous))
    expiry: dict[str, float] = {}
    drive = {"on": False, "since": 0.0, "hidden_until": 0.0, "at": None}
    animate = ct.c_int(1)
    user.SystemParametersInfoW(0x1042, 0, ct.byref(animate), 0)  # SPI_GETCLIENTAREAANIMATION: Windows' reduce-motion
    point = wintypes.POINT()

    def follow() -> None:
        """Keep the takeover halo on the pointer: a ring that locks on, a soft pulse, and the stop hint."""
        if not drive["on"]:
            canvas.delete("drive")
            drive["at"] = None
            return
        now = time.monotonic()
        if now < drive["hidden_until"] or not user.GetCursorPos(ct.byref(point)):
            canvas.delete("drive")
            drive["at"] = None
            root.after(16, follow)
            return
        px, py = point.x - x, point.y - y
        if drive["at"] is None:  # (re)create at the pointer; later frames only move and reshape
            canvas.delete("drive")
            for name in ("pulse", "ring"):
                canvas.create_oval(px, py, px, py, outline=ACCENT, width=2, tags=("drive", f"drive-{name}"))
            label = canvas.create_text(0, 0, text="Raven is driving  ·  Esc Esc to stop", anchor="nw", fill="white",
                                       font=("Segoe UI", -15, "bold"), tags=("drive", "drive-tag"))
            l, t, r, b = canvas.bbox(label)
            canvas.tag_lower(canvas.create_rectangle(l - 10, t - 5, r + 10, b + 5, fill="#16181d", outline=ACCENT,
                                                     width=1, tags=("drive", "drive-tag")), label)
            drive["at"], drive["size"] = (l - 10, t - 5), (r - l + 20, b - t + 10)  # bbox is empty once hidden
        age = now - drive["since"]
        lock = min(1.0, age / 0.22)
        radius = 15 + 13 * (1 - lock) ** 3  # ease-out: the ring closes in on the pointer, then holds
        canvas.coords("drive-ring", px - radius, py - radius, px + radius, py + radius)
        if animate.value and lock >= 1.0:
            phase = ((age - 0.22) % 1.6) / 1.6
            grow = 1 - (1 - phase) ** 3
            pulse = 15 + 19 * grow
            canvas.coords("drive-pulse", px - pulse, py - pulse, px + pulse, py + pulse)
            canvas.itemconfigure("drive-pulse", width=max(1, round(3 * (1 - grow))),
                                 state="normal" if phase < 0.85 else "hidden")
        else:
            canvas.itemconfigure("drive-pulse", state="hidden")
        (l, t), (tw, th) = drive["at"], drive["size"]
        tx = px + 26 if px + 26 + tw < w else px - 26 - tw  # flip left at the screen's right edge
        ty = py + 30 if py + 30 + th < h else py - 30 - th
        canvas.move("drive-tag", tx - l, ty - t)
        drive["at"] = (tx, ty)
        canvas.itemconfigure("drive-tag", state="normal" if age > 0.12 else "hidden")
        root.after(16, follow)

    def pump() -> None:
        while True:
            try:
                tag, items, seconds = _commands.get_nowait()
            except queue.Empty:
                break
            if tag == "__drive__":
                if items and not drive["on"]:
                    drive.update(on=True, since=time.monotonic(), at=None)
                    follow()
                elif not items:
                    drive["on"] = False
                    canvas.delete("drive")
                continue
            if tag == "__hide__":
                drive["hidden_until"] = time.monotonic() + seconds
                canvas.delete("drive")
                drive["at"] = None
                continue
            canvas.delete(tag)
            for kind, coords, opts in items:
                item = getattr(canvas, f"create_{kind}")(
                    *(c - (x if i % 2 == 0 else y) for i, c in enumerate(coords)), tags=tag, **opts)
                if kind == "text":  # dark backing box so the note reads over any app
                    l, t, r, b = canvas.bbox(item)
                    canvas.tag_lower(canvas.create_rectangle(l - 12, t - 8, r + 12, b + 8, fill="#16181d",
                                                             outline=ACCENT, width=2, tags=tag), item)
            if items:
                expiry[tag] = time.monotonic() + seconds
        now = time.monotonic()
        for tag in [t for t, end in expiry.items() if end <= now]:
            canvas.delete(tag)
            del expiry[tag]
        root.after(40, pump)

    pump()
    _ready.set()
    root.mainloop()


def start() -> None:
    """Create the overlay once, before a desktop task touches any window (creation briefly takes focus)."""
    global _thread
    with _lock:
        if _thread is None:
            _thread = threading.Thread(target=_run, name="raven-overlay", daemon=True)
            _thread.start()
    _ready.wait(5)


def _send(tag: str, items: list, seconds: float) -> None:
    start()
    _commands.put((tag, items, seconds))


def show(rect: tuple[int, int, int, int] | None, note: str, seconds: float = 10.0) -> None:
    """Circle ``rect`` (left, top, right, bottom) and put ``note`` beside it; with no rect, a caption at the top."""
    items = []
    user = ct.windll.user32
    if rect:
        left, top, right, bottom = rect
        pad = 12
        items.append(("oval", (left - pad, top - pad, right + pad, bottom + pad), {"outline": ACCENT, "width": 5}))
        tx, ty, anchor = left, bottom + pad + 10, "nw"
    else:
        tx, ty, anchor = user.GetSystemMetrics(76) + user.GetSystemMetrics(78) // 2, user.GetSystemMetrics(77) + 40, "n"
    if note:
        items.append(("text", (tx, ty), {"text": note, "anchor": anchor, "fill": "white", "width": 520,
                                         "font": ("Segoe UI", -26, "bold")}))
    _send("show", items, seconds)


def mark(x: int, y: int) -> None:
    """Flash a ring where Raven clicked, so the user can follow along."""
    _send("mark", [("oval", (x - 18, y - 18, x + 18, y + 18), {"outline": ACCENT, "width": 4})], 0.7)


def driving(on: bool) -> None:
    """Show or remove the takeover halo that follows the pointer while Raven drives."""
    if on:
        _send("__drive__", [True], 0)
    elif _thread is not None:
        _commands.put(("__drive__", [], 0))


def clear() -> None:
    """Remove the note and any click ring, e.g. before Raven reads the screen's pixels (the halo hides briefly)."""
    if _thread is not None:
        _commands.put(("show", [], 0))
        _commands.put(("mark", [], 0))
        _commands.put(("__hide__", [], 0.6))


def hwnd() -> int:
    """The overlay's window handle once started (0 before), for checks that it never takes focus or clicks."""
    return _hwnd
