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

from . import takeover

KEY = "#010203"  # drawn in this colour = fully transparent
ACCENT = "#ff9f1c"
WS_EX = 0x08000000 | 0x00080000 | 0x00000080 | 0x00000020 | 0x00000008  # NOACTIVATE LAYERED TOOLWINDOW TRANSPARENT TOPMOST

_commands: queue.Queue = queue.Queue()
_ready = threading.Event()
_capture_safe = threading.Event()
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
    # Exclude the HUD and teach marks from window captures on Windows 11.
    excluded = user.SetWindowDisplayAffinity(_hwnd, 0x11)
    if excluded:
        _capture_safe.set()
    root.update()
    # Tk activates its window once at creation whatever the styles; give the user's app its focus straight back.
    if previous and user.GetForegroundWindow() != previous:
        user.SetForegroundWindow(ct.c_void_p(previous))
    expiry: dict[str, float] = {}
    drive = {"on": False, "since": 0.0, "hidden_until": 0.0, "at": None}
    animate = ct.c_int(1)
    user.SystemParametersInfoW(0x1042, 0, ct.byref(animate), 0)  # SPI_GETCLIENTAREAANIMATION: Windows' reduce-motion
    point = wintypes.POINT()

    activities: dict[str, tuple[str, bool]] = {}

    def draw_activity() -> None:
        canvas.delete("activity")
        if not activities:
            return
        # Prefer the task actually controlling input over queued and background work.
        label, desktop = max(reversed(activities.values()), key=lambda pair: pair[1])
        hint = "   ·   Esc twice to stop" if desktop else ""
        cx = user.GetSystemMetrics(0) // 2 - x
        top = 12 - y
        text = canvas.create_text(cx, top + 8, text=f"Raven   ·   {label}{hint}", anchor="n",
                                  font=("Segoe UI", -15, "bold"), fill="#f6f5f2", tags="activity")
        l, t, r, b = canvas.bbox(text)
        box = canvas.create_rectangle(l - 31, t - 7, r + 14, b + 7, fill="#191a1d", outline="#615644",
                                      width=1, tags="activity")
        canvas.tag_lower(box, text)
        mid = (t + b) // 2
        canvas.create_oval(l - 19, mid - 4, l - 11, mid + 4, fill=ACCENT, outline="", tags="activity")

    def follow() -> None:
        """Keep the takeover halo on the pointer: a ring that locks on, and a soft pulse."""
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
            drive["at"] = (px, py)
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
        root.after(16, follow)

    def pump() -> None:
        while True:
            try:
                tag, items, seconds = _commands.get_nowait()
            except queue.Empty:
                break
            if tag == "__activity__":
                task_id, label, desktop = items
                if label:
                    activities[task_id] = (label, desktop)
                else:
                    activities.pop(task_id, None)
                draw_activity()
                continue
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
        if _thread is None or not _thread.is_alive():
            _ready.clear()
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


def annotate(shape: str, coords: tuple, note: str) -> None:
    kind = "line" if shape == "arrow" else "rectangle"
    style = {"fill": ACCENT, "arrow": "last", "arrowshape": (18, 22, 8)} if kind == "line" else {"outline": ACCENT}
    items = [(kind, coords, {**style, "width": 4})]
    if note:
        items.append(("text", (coords[0], coords[1] + 18), {"text": " ".join(note.split()), "anchor": "nw",
                      "fill": "white", "width": 420, "font": ("Segoe UI", -18, "bold")}))
    _send("show", items, 12.0)


def mark(x: int, y: int) -> None:
    """Flash a ring where Raven clicked, so the user can follow along."""
    _send("mark", [("oval", (x - 18, y - 18, x + 18, y + 18), {"outline": ACCENT, "width": 4})], 0.7)


def activity(task_id: str, label: str | None, desktop: bool) -> None:
    if takeover.notch.alive():
        label = None  # the notch shows it; this line is only for when there is no notch
    _commands.put(("__activity__", (task_id, label, desktop), 0))


def driving(on: bool) -> None:
    """Show or remove the takeover halo that follows the pointer while Raven drives."""
    if on:
        _send("__drive__", [True], 0)
    elif _thread is not None:
        _commands.put(("__drive__", [], 0))


def clear_marks() -> None:
    if _thread is not None:
        _commands.put(("show", [], 0))
        _commands.put(("mark", [], 0))


def clear() -> None:
    """Remove the note and any click ring, e.g. before Raven reads the screen's pixels (the halo hides briefly)."""
    if _thread is not None and not _capture_safe.is_set():
        clear_marks()
        _commands.put(("__hide__", [], 0.6))


def hwnd() -> int:
    """The overlay's window handle once started (0 before), for checks that it never takes focus or clicks."""
    return _hwnd
