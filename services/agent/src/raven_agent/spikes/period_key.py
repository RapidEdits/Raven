"""Period-key feasibility spike (milestone 5). Run by the user: scripts/spike-period-key.ps1.

Question: can "." activate Raven on Windows, and what does that do to normal typing?

Installs a low-level keyboard hook (WH_KEYBOARD_LL) for a limited time. Privacy: the callback looks ONLY at the
virtual-key code; it returns immediately for every key except "." (VK_OEM_PERIOD, numpad VK_DECIMAL). Nothing about
other keys is stored, counted or printed.

Modes
  observe  every "." passes through to the app (Raven would only listen)
  exact    every "." is consumed (global activation; shows the conflict with typing a full stop anywhere)
  scoped   "." is consumed only when the focused control is NOT an editable text field (UI Automation)

For each "." it records: time, whether it was an auto-repeat or injected, the foreground process, the focused
control's type and whether Raven judged it editable (and how old that judgement was), the decision, and the hook
callback's own latency. A summary and a JSON report are written at the end.
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import statistics
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WH_KEYBOARD_LL = 13
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP, WM_QUIT = 0x0100, 0x0101, 0x0104, 0x0105, 0x0012
VK_OEM_PERIOD, VK_DECIMAL = 0xBE, 0x6E
LLKHF_INJECTED = 0x10
UIA_EDIT, UIA_DOCUMENT, UIA_COMBOBOX = 50004, 50030, 50003
UIA_VALUE_PATTERN = 10002
CONTROL_NAMES = {50000: "Button", 50003: "ComboBox", 50004: "Edit", 50005: "Hyperlink", 50007: "ListItem",
                 50008: "List", 50011: "MenuItem", 50020: "Text", 50025: "Custom", 50026: "Group", 50030: "Document",
                 50032: "Window", 50033: "Pane", 50018: "Tab", 50019: "TabItem", 50023: "Tree", 50024: "TreeItem"}


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
user32.SetWindowsHookExW.restype = wt.HHOOK
user32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [wt.HHOOK]
kernel32.GetModuleHandleW.restype = wt.HMODULE


def foreground_process() -> str:
    hwnd = user32.GetForegroundWindow()
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return f"pid {pid.value}"
    buf = ctypes.create_unicode_buffer(512)
    size = wt.DWORD(512)
    ok = kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
    kernel32.CloseHandle(h)
    return os.path.basename(buf.value) if ok else f"pid {pid.value}"


class FocusWatcher(threading.Thread):
    """Polls the focused UI element every 150 ms in its own COM thread. The hook only reads the cached verdict,
    because a low-level hook must return fast (Windows drops slow hooks)."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.verdict = {"editable": None, "control": "unknown", "class": "", "at": 0.0, "error": None}
        self.samples_ms: list[float] = []
        self.stop = threading.Event()

    def run(self) -> None:
        try:
            import comtypes
            import comtypes.client

            comtypes.CoInitialize()
            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as UIA

            uia = comtypes.client.CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation)
        except Exception as exc:  # report, do not crash the spike
            self.verdict["error"] = f"UI Automation unavailable: {type(exc).__name__}: {exc}"
            return
        while not self.stop.is_set():
            t0 = time.perf_counter()
            try:
                el = uia.GetFocusedElement()
                ctype = el.CurrentControlType
                cls = el.CurrentClassName or ""
                editable = False
                if ctype in (UIA_EDIT, UIA_DOCUMENT, UIA_COMBOBOX):
                    editable = True
                    try:
                        vp = el.GetCurrentPattern(UIA_VALUE_PATTERN)
                        if vp:
                            vp = vp.QueryInterface(UIA.IUIAutomationValuePattern)
                            editable = not vp.CurrentIsReadOnly
                    except Exception:
                        pass
                self.verdict = {"editable": editable, "control": CONTROL_NAMES.get(ctype, str(ctype)), "class": cls[:60],
                                "at": time.monotonic(), "error": None}
            except Exception as exc:
                self.verdict = {"editable": None, "control": "unknown", "class": "", "at": time.monotonic(),
                                "error": f"{type(exc).__name__}"}
            self.samples_ms.append((time.perf_counter() - t0) * 1000)
            self.stop.wait(0.15)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mode", choices=["observe", "exact", "scoped"], default="observe")
    ap.add_argument("--seconds", type=int, default=90)
    ap.add_argument("--report", default="")
    args = ap.parse_args(argv)

    watcher = FocusWatcher()
    watcher.start()
    events: list[dict] = []
    down: set[int] = set()
    hook_us: list[float] = []

    @HOOKPROC
    def proc(n_code: int, w_param: int, l_param: int) -> int:
        if n_code == 0:
            kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            vk = kb.vkCode
            if vk in (VK_OEM_PERIOD, VK_DECIMAL):  # every other key: pass through untouched, never recorded
                t0 = time.perf_counter()
                if w_param in (WM_KEYUP, WM_SYSKEYUP):
                    down.discard(vk)
                    consume = bool(events) and events[-1]["consumed"] and events[-1]["vk"] == vk
                else:
                    repeat = vk in down
                    down.add(vk)
                    v = dict(watcher.verdict)
                    if args.mode == "exact":
                        consume = True
                    elif args.mode == "scoped":
                        consume = v["editable"] is False  # unknown -> do not consume (typing wins)
                    else:
                        consume = False
                    events.append({
                        "t": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "vk": vk,
                        "key": "numpad ." if vk == VK_DECIMAL else ".", "repeat": repeat,
                        "injected": bool(kb.flags & LLKHF_INJECTED), "app": foreground_process(),
                        "control": v["control"], "editable": v["editable"],
                        "verdict_age_ms": round((time.monotonic() - v["at"]) * 1000) if v["at"] else None,
                        "consumed": consume, "activation": consume or args.mode == "observe" and not repeat,
                    })
                    e = events[-1]
                    print(f"  '.' in {e['app']:<22} focus={e['control']:<9} editable={str(e['editable']):<5} "
                          f"{'REPEAT ' if repeat else ''}-> {'CONSUMED (Raven activates)' if consume else 'passed through'}"
                          f"{' (Raven would activate)' if args.mode == 'observe' and not repeat else ''}", flush=True)
                hook_us.append((time.perf_counter() - t0) * 1e6)
                if consume:
                    return 1
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, proc, kernel32.GetModuleHandleW(None), 0)
    if not hook:
        print(f"FAILED to register the keyboard hook (error {ctypes.get_last_error()}).")
        return 2
    print(f"Hook registered. Mode: {args.mode}. Listening for '.' only, for {args.seconds} s. Other keys are ignored.")
    tid = kernel32.GetCurrentThreadId()
    threading.Timer(args.seconds, lambda: user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)).start()
    msg = wt.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))
    user32.UnhookWindowsHookEx(hook)
    watcher.stop.set()

    presses = [e for e in events if not e["repeat"]]
    summary = {
        "mode": args.mode, "seconds": args.seconds, "presses": len(presses), "repeats": len(events) - len(presses),
        "consumed": sum(e["consumed"] for e in events),
        "by_app": {app: sum(1 for e in presses if e["app"] == app) for app in sorted({e["app"] for e in presses})},
        "editable_unknown": sum(1 for e in presses if e["editable"] is None),
        "hook_latency_us_median": round(statistics.median(hook_us), 1) if hook_us else None,
        "hook_latency_us_max": round(max(hook_us), 1) if hook_us else None,
        "uia_poll_ms_median": round(statistics.median(watcher.samples_ms), 1) if watcher.samples_ms else None,
        "uia_error": watcher.verdict.get("error"),
    }
    print("\nSUMMARY " + json.dumps(summary))
    if args.report:
        Path(args.report).write_text(json.dumps({"summary": summary, "events": events}, indent=2), encoding="utf-8")
        print(f"Report: {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
