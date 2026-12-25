"""Skydive mode: teach overlay (S1) and user takeover (S2). See docs/skydive-goal.md."""

import pytest

from raven_agent import overlay
from raven_agent.config import Settings
from raven_agent.desktop import DesktopError, DesktopSession
from raven_agent.takeover import Rules

from .conftest import make_client
from .test_agent_loop import ScriptedProvider


def rules():
    events = []
    return Rules(lambda: events.append("pause"), lambda: events.append("stop")), events


def test_only_the_users_own_input_takes_over():
    r, events = rules()
    r.mouse(100, 100, False)
    r.mouse(110, 105, False)  # a bump, not a takeover
    r.mouse(900, 900, True)  # Raven's injected input
    r.key(0x41, True, 1.0)
    assert events == []
    r.mouse(160, 100, False)
    r.mouse(400, 400, False)
    assert events == ["pause"]  # once


def test_escape_twice_stops_and_a_single_key_pauses():
    r, events = rules()
    r.key(0x1B, False, 10.0)
    r.key(0x1B, False, 10.4)
    assert events == ["pause", "stop"]
    r, events = rules()
    r.key(0x1B, False, 10.0)
    r.key(0x41, False, 10.1)
    r.key(0x1B, False, 10.2)  # Esc, other key, Esc is not a double Escape
    r.key(0x1B, False, 11.0)  # too slow
    assert events == ["pause"]


def test_show_validates_and_circles_the_observed_control(monkeypatch):
    shown = []
    monkeypatch.setattr(overlay, "show", lambda rect, note: shown.append((rect, note)))
    session = object.__new__(DesktopSession)
    fingerprint = ((1, 2), 10, 20, 110, 60, True, False)
    session.controls, session.regions = {"d1_1": fingerprint}, {}
    session._read_ui = lambda: {"items": [(fingerprint, {})]}
    session._show("d1_1", "Click Import here")
    session._show("", "Open the File menu first")
    assert shown == [((10, 20, 110, 60), "Click Import here"), (None, "Open the File menu first")]
    for ref, note in [("", ""), ("d1_1", "x" * 161), ("d1_1", "two\nlines"), ("d9_9", "gone")]:
        with pytest.raises(DesktopError):
            session._show(ref, note)
    session._read_ui = lambda: {"items": []}
    with pytest.raises(DesktopError, match="moved"):
        session._show("d1_1", "stale")


def _control(runtime, label, focused=False, left=0):
    return ((runtime,), left, 0, left + 10, 10, True, False), {"role": "button", "label": label, "clickable": True,
                                                                  "focused": focused}


def test_control_rows_carry_flags_only_when_they_apply():
    from raven_agent.desktop import _row
    assert _row("d1", {"role": "button", "label": "ok", "clickable": True, "focused": False}) == "d1 button: ok"
    assert _row("d2", {"role": "window", "label": "", "clickable": False, "focused": False}) == "d2 window (not clickable)"
    assert _row("d3", {"role": "button", "label": "send", "clickable": False, "focused": True, "needs_user": True}) \
        == "d3 button: send (focused) (needs_user)"


def test_after_an_action_only_changes_are_sent_with_stable_ids():
    from raven_agent.desktop import Window
    session = object.__new__(DesktopSession)
    session.generation, session.identities, session.identity_window, session.public = 0, {}, None, {}
    window = Window(1, 2, "Notepad")
    session._foreground = lambda: window
    screens = [
        [_control(i, label, focused=(i == 1)) for i, label in enumerate(["file", "edit", "view", "help", "save", "open"], 1)],
        # focus moved file -> edit, "help" closed, "ok" appeared, "view" moved on screen (same runtime ID)
        [_control(1, "file"), _control(2, "edit", focused=True), _control(3, "view", left=50), _control(5, "save"),
         _control(6, "open"), _control(7, "ok")],
    ]
    session._read_ui = lambda: {"app": "Notepad", "editable_focused": False, "items": screens.pop(0)}
    full = session._look(changes=True)["desktop_observation"]  # nothing to compare with yet
    assert full["controls"][0] == "d1_1 button: file (focused)"  # one line per control, not a JSON object
    ids = {row.split(": ")[1].split(" ")[0]: row.split(" ")[0] for row in full["controls"]}
    diff = session._look(changes=True)["desktop_changes"]
    assert diff["added"] == [f"{session.identities[(7,)]} button: ok"]
    assert diff["changed"] == [f"{ids['file']} button: file", f"{ids['edit']} button: edit (focused)"]
    assert diff["removed"] == [ids["help"]] and diff["unchanged"] == 3
    assert session.controls[ids["view"]][1] == 50  # same ID, new position: clicks use the current rectangle
    session._read_ui = lambda: {"app": "Notepad", "editable_focused": False,
                                "items": [_control(i, "new") for i in range(20, 26)]}
    assert "desktop_observation" in session._look(changes=True)  # mostly new screen: full list again
    session._foreground = lambda: Window(9, 2, "Notepad")
    session._read_ui = lambda: {"app": "Notepad", "editable_focused": False, "items": [_control(20, "new")]}
    assert "desktop_observation" in session._look(changes=True)  # another window: full list


def test_a_failed_step_stops_the_rest_of_the_plan(tmp_path, monkeypatch):
    executed = []

    class Planned:
        def __init__(self, model):
            pass

        def execute(self, name, args):
            executed.append(args.get("target_id") or args.get("keys"))
            if args.get("target_id") == "label:open":
                return {"status": "failed", "error": {"code": "desktop_control", "message": "No clickable control"}}
            return {"status": "succeeded", "desktop_changes": {"added": [], "changed": [], "removed": [], "unchanged": 5}}

    monkeypatch.setattr("raven_agent.tasks.DesktopSession", Planned)
    plan = [("desktop_click", {"target_id": "d1_1"}), ("desktop_click", {"target_id": "label:open"}),
            ("desktop_key", {"keys": "Enter"})]
    model = ScriptedProvider([plan, "Re-planned and stopped."])
    with make_client(Settings(data_dir=tmp_path, desktop_control=True), model) as client:
        chat = client.post("/chats", json={}).json()["id"]
        result = client.post(f"/chats/{chat}/messages", json={"text": "Open a file in Notepad.", "mode": "desktop"})
        assert client.get(f"/tasks/{result.json()['task_id']}").json()["status"] == "completed"
    assert executed == ["d1_1", "label:open"]  # Enter never ran
    import json
    results = [json.loads(m.text) for m in model.requests[-1].messages if m.role == "tool"]
    assert [r["status"] for r in results] == ["succeeded", "failed", "skipped"]
    assert results[2]["error"]["code"] == "plan_stopped"


def _planned_session(results, stop_after=None):
    session = object.__new__(DesktopSession)
    session.identity_window, session.observed, session.state = "w", True, {"app": "Notepad"}
    session.public = {f"d{i}": {"role": "button", "label": str(i), "clickable": True, "focused": False} for i in range(6)}
    ran = []

    def execute(name, args):
        ran.append((name, args))
        if name == "desktop_type":  # typing focuses the editor
            session.public = {**session.public, "d0": {"role": "button", "label": "0", "clickable": True, "focused": True}}
        return results.pop(0)
    session.execute = execute
    session.should_stop = (lambda: len(ran) >= stop_after) if stop_after else (lambda: False)
    return session, ran


def test_plan_preserves_blender_verification_result():
    session, _ = _planned_session([{"status": "succeeded", "result": "nonmanifold=0"}])
    out = session._plan([{"action": "blender", "code": "result = 'nonmanifold=0'"}])
    assert out["steps"][0]["result"] == "nonmanifold=0"


def test_plan_runs_steps_in_order_and_reports_one_change_summary():
    ok = {"status": "succeeded"}
    session, ran = _planned_session([ok, ok, ok])
    out = session._plan([{"action": "click", "target_id": "d1"}, {"action": "type", "text": "hello"},
                         {"action": "key", "keys": "Enter"}])
    assert [n for n, _ in ran] == ["desktop_click", "desktop_type", "desktop_key"]
    assert ran[1] == ("desktop_type", {"text": "hello"})
    assert out["status"] == "succeeded" and [s["status"] for s in out["steps"]] == ["succeeded"] * 3
    assert out["desktop_changes"]["changed"] == ["d0 button: 0 (focused)"]  # against the screen before the plan


def test_a_plan_can_start_by_focusing_an_app_by_name():
    session, ran = _planned_session([{"status": "succeeded"}, {"status": "succeeded"}])
    session._plan([{"action": "focus", "app": "Notepad"}, {"action": "type", "text": "hi"}])
    assert ran[0] == ("desktop_focus", {"window_id": "Notepad"})


def test_focus_by_app_name_picks_the_frontmost_window_of_that_app():
    from types import SimpleNamespace
    from raven_agent.desktop import Window
    front, back = Window(11, 1, "Notepad"), Window(12, 1, "Notepad")
    session = object.__new__(DesktopSession)
    session.windows, session.regions = {}, {}

    def listed():
        session.windows = {"w1_1": Window(10, 2, "Excel"), "w1_2": front, "w1_3": back}
        return {"windows": [{"id": ref, "app": w.app} for ref, w in session.windows.items()]}
    session._list = listed
    session._window = lambda handle: {10: Window(10, 2, "Excel"), 11: front, 12: back}[handle]
    session.user = SimpleNamespace(IsWindowVisible=lambda h: 1, IsIconic=lambda h: 0,
                                   SetForegroundWindow=lambda h: 1, GetForegroundWindow=lambda: 11)
    session._focus("notepad")
    assert session.selected == front
    session._launch = lambda name: launched.append(name)  # an app that is not open is opened instead
    launched = []
    session._focus("Word")
    assert launched == ["Word"]


def test_plan_stops_at_a_failure_or_when_the_user_takes_over():
    fail = {"status": "failed", "error": {"code": "desktop_control", "message": "The control moved"}}
    session, ran = _planned_session([{"status": "succeeded"}, fail])
    out = session._plan([{"action": "key", "keys": "Alt+F"}, {"action": "click", "target_id": "label:open"},
                         {"action": "key", "keys": "Enter"}])
    assert len(ran) == 2 and out["status"] == "partial" and out["steps"][-1]["error"] == "The control moved"
    session, ran = _planned_session([{"status": "succeeded"}], stop_after=1)
    out = session._plan([{"action": "key", "keys": "Alt+F"}, {"action": "key", "keys": "Enter"}])
    assert len(ran) == 1 and out["steps"][-1]["status"] == "skipped"
    for bad in ([], [{"action": "delete"}], [{"action": "click"}], [{"action": "key", "keys": "A"}] * 13):
        with pytest.raises(DesktopError):
            session._plan(bad)


def test_a_plan_without_a_focused_app_says_how_to_start():
    session, ran = _planned_session([])
    session.observed, session.selected = False, None
    with pytest.raises(DesktopError, match='"focus"'):
        session._plan([{"action": "type", "text": "hi"}])
    assert ran == []


def test_a_click_follows_a_menu_item_that_slid_into_place():
    session = object.__new__(DesktopSession)
    before = ((7, 1), 100, 40, 200, 60, True, False)
    after = ((7, 1), 100, 90, 200, 110, True, False)  # the menu finished its slide-in animation
    session.controls, session.public = {"d1": before}, {"d1": {"label": "undo", "clickable": True}}
    session._read_ui = lambda: {"items": [(after, {})]}
    clicked = []
    session._click_at = lambda x, y: clicked.append((x, y))
    session._click("label:undo")
    assert clicked == [(150, 100)]
    session._read_ui = lambda: {"items": [(((9, 9),) + before[1:], {})]}  # WinUI: new runtime ID, same place
    session._click("d1")
    assert clicked[-1] == (150, 50)
    session._read_ui = lambda: {"items": [(((8, 1),) + after[1:], {})]}  # new ID and moved: not provably the same
    with pytest.raises(DesktopError, match="moved"):
        session._click("d1")


def test_menu_items_are_chosen_with_the_accessibility_invoke_action(monkeypatch):
    monkeypatch.setattr(overlay, "mark", lambda x, y: None)
    session = object.__new__(DesktopSession)
    item = ((5,), 10, 20, 110, 40, True, False)
    session.controls, session.public = {"d1": item}, {"d1": {"label": "undo", "role": "menu item", "clickable": True}}
    calls = []

    def read_ui(invoke=None):
        calls.append(invoke)
        return {"invoked": True} if invoke else {"items": [(item, {})]}
    session._read_ui = read_ui
    session._click_at = lambda x, y: pytest.fail("menu items must not get a synthetic click")
    session._click("label:undo")
    assert calls == [None, (10, 20, 110, 40)]
    session._read_ui = lambda invoke=None: {} if invoke else {"items": [(item, {})]}
    with pytest.raises(DesktopError, match="closed"):
        session._click("d1")


def test_labels_of_any_app_keep_interface_names_and_drop_content():
    from raven_agent.desktop import RISKY, _clean_label
    assert _clean_label("multiply by", "button") == "multiply by"
    assert _clean_label("open", "list item") == "open"  # allow-listed words pass for any role
    for label, role in [("invoice_2026.pdf", "list item"), ("re: lunch tomorrow", "data item"), ("a@b.com", "button"),
                        ("call 555 1234", "button"), (r"c:\users\x", "button"), ("x" * 41, "button"),
                        ("one two three four five six seven", "button"), ('"quoted text"', "button")]:
        assert _clean_label(label, role) == "", label
    assert all(RISKY.search(w) for w in ["send", "delete file", "pay now", "sign out", "log out", "empty recycle bin"])
    assert not any(RISKY.search(w) for w in ["sender", "open", "save", "paste", "seven", "payload"])


def test_any_app_is_allowed_except_blocked_ones_and_store_apps_resolve_to_their_content_process(monkeypatch):
    from types import SimpleNamespace
    from pathlib import Path
    session = object.__new__(DesktopSession)
    processes = {1: (Path(r"C:\Windows\System32\ApplicationFrameHost.exe"), 10), 2: (Path(r"C:\Apps\CalcApp.exe"), 20),
                 3: (Path(r"C:\Windows\System32\cmd.exe"), 30), 4: (Path(r"D:\Tools\Paint.NET.exe"), 40),
                 5: (Path(r"D:\Fake\notepad.exe"), 50), 6: (Path(r"C:\Users\x\AppData\Claude\claude.exe"), 60)}
    session._process = lambda handle: processes.get(handle, (None, 0))
    session.user = SimpleNamespace(FindWindowExW=lambda parent, after, cls, name: 2 if parent == 1 else 0,
                                   GetWindowLongW=lambda handle, index: 0, GetWindowTextW=lambda handle, buf, n: 5)
    store = session._window(1)
    assert (store.handle, store.pid, store.app) == (1, 20, "CalcApp")  # frame window, content process
    assert session._window(4).app == "Paint.NET"
    for blocked in (3, 5, 6):  # a shell, a listed name outside trusted folders, another AI agent
        assert session._window(blocked) is None
    session.user.GetWindowLongW = lambda handle, index: 0x80  # tool windows (palettes, overlays) are not apps
    assert session._window(4) is None


def test_label_targets_resolve_to_one_clickable_control():
    session = object.__new__(DesktopSession)
    session.public = {"d1": {"label": "open", "clickable": True}, "d2": {"label": "save", "clickable": True},
                      "d3": {"label": "save", "clickable": True}, "d4": {"label": "close", "clickable": False}}
    assert session._resolve("label:Open") == "d1" and session._resolve("d9") == "d9"
    for ref in ("label:save", "label:close", "label:missing"):
        with pytest.raises(DesktopError):
            session._resolve(ref)


def test_settle_waits_for_the_app_to_go_quiet():
    import threading, time
    from raven_agent import desktop
    start = time.monotonic()
    desktop._settle(999_001)
    assert time.monotonic() - start < 0.3  # nothing happening: barely waits

    def busy():
        end = time.monotonic() + 0.4
        while time.monotonic() < end:
            desktop._last_event[999_002] = time.monotonic()
            time.sleep(0.03)
    threading.Thread(target=busy).start()
    start = time.monotonic()
    desktop._settle(999_002)
    assert 0.45 <= time.monotonic() - start < 1.1  # waited for the dialog to finish opening


def test_user_takeover_pauses_a_running_desktop_task(tmp_path, monkeypatch):
    stopped = []

    class Watched:
        def __init__(self, model):
            pass

        def watch(self, on_pause, on_stop):
            self.on_pause = on_pause
            return lambda: stopped.append(True)

        def execute(self, name, args):
            self.on_pause()  # the user grabs the mouse while this action runs
            return {"status": "succeeded"}

    monkeypatch.setattr("raven_agent.tasks.DesktopSession", Watched)
    model = ScriptedProvider([[("desktop_observe", {})], [("desktop_observe", {})], "unreachable"])
    with make_client(Settings(data_dir=tmp_path, desktop_control=True), model) as client:
        chat = client.post("/chats", json={}).json()["id"]
        result = client.post(f"/chats/{chat}/messages", json={"text": "Open Notepad.", "mode": "desktop"})
        task = client.get(f"/tasks/{result.json()['task_id']}").json()
    assert task["status"] == "paused" and task["status_reason"].startswith("you took control")
    assert stopped == [True]


def _state(*controls, editable=False):
    return {"editable_focused": editable, "items": [(None, {"label": label, "focused": focused, **extra})
                                                     for label, focused, extra in controls]}


def test_keys_that_may_send_delete_or_confirm_are_left_to_the_user():
    from raven_agent.desktop import _key_risk
    chat = _state(("message", True, {}), ("send", False, {"needs_user": True}), editable=True)
    assert _key_risk("Enter", chat, listed=False)  # Enter in a chat box with a Send button
    assert _key_risk("Shift+Enter", chat, listed=False) is None  # a new line, not a send
    for chord in ("Ctrl+Enter", "Alt+S", "Ctrl+D", "Shift+Delete"):
        assert _key_risk(chord, _state(editable=True), listed=False), chord
    files = _state(("report", True, {}))
    assert _key_risk("Delete", files, listed=False)  # deletes the selected item
    assert _key_risk("Delete", _state(editable=True), listed=False) is None  # deletes text
    dialog = _state(("yes", True, {}), ("no", False, {}))
    assert _key_risk("Enter", dialog, listed=True) and _key_risk("Space", dialog, listed=False)
    assert _key_risk("Enter", _state(("delete", True, {"needs_user": True})), listed=True)
    notepad = _state(("text editor", True, {}), editable=True)
    for chord in ("Enter", "Ctrl+S", "Ctrl+A", "Delete", "Backspace"):
        assert _key_risk(chord, notepad, listed=False) is None, chord
    assert _key_risk("Ctrl+D", _state(), listed=True) is None  # After Effects: duplicate layer


def test_a_refused_key_is_never_sent_and_says_it_needs_the_user():
    from raven_agent.desktop import Window
    session = object.__new__(DesktopSession)
    session.user = type("U", (), {"SetThreadDpiAwarenessContext": staticmethod(lambda c: 0),
                                  "GetForegroundWindow": staticmethod(lambda: 1)})()
    session.observed, session.selected = True, Window(1, 2, "Mail")
    session._read_ui = lambda: _state(editable=True)
    session._listed = lambda window: False
    session._key = lambda chord: pytest.fail("a refused key must not be sent")
    out = session.execute("desktop_key", {"keys": "Ctrl+Enter"})
    assert out["status"] == "failed" and out["error"]["code"] == "needs_user"


def test_check_text_answers_only_true_or_false():
    session = object.__new__(DesktopSession)
    session.user = type("U", (), {"SetThreadDpiAwarenessContext": staticmethod(lambda c: 0)})()
    looked = []
    session._read_ui = lambda find=None: looked.append(find) or {"matches": find == "84"}
    assert session.execute("desktop_check_text", {"expected": " 84 "}) == {"status": "succeeded", "matches": True}
    assert session.execute("desktop_check_text", {"expected": "85"})["matches"] is False
    for bad in ("", "x" * 81, "two\nlines"):
        assert session.execute("desktop_check_text", {"expected": bad})["status"] == "failed"
    assert looked == ["84", "85"]


def test_vision_fallback_returns_roles_and_clean_labels_only():
    from types import SimpleNamespace
    from raven_agent.desktop import Window
    from raven_agent.desktop_vision import SeenControl, SeenControls
    session = object.__new__(DesktopSession)
    session.generation, session.regions, session.held = 0, {}, set()
    session._foreground = lambda: Window(1, 2, "Pixel Paint")
    session._bounds = lambda: (0, 0, 1000, 500)
    session._capture = lambda: (None, (0, 0, 1000, 500))
    seen = [SeenControl(role="button", label="Zoom in", left=10, top=10, right=60, bottom=40),
            SeenControl(role="list", label="holiday photos 2026", left=0, top=100, right=300, bottom=900),
            SeenControl(role="button", label="a@b.com", left=70, top=10, right=120, bottom=40),
            SeenControl(role="button", label="Delete", left=130, top=10, right=180, bottom=40)]
    session.vision = SimpleNamespace(controls=lambda image: SeenControls(controls=seen),
                                     describe=lambda *a: pytest.fail("no content descriptions outside video editors"))
    rows = session._see("window")["desktop_observation"]["seen_controls"]
    assert [(r["role"], r["label"]) for r in rows] == [("button", "zoom in"), ("list", ""), ("button", ""),
                                                        ("button", "delete")]
    assert rows[3]["needs_user"] and "needs_user" not in rows[0]
    with pytest.raises(DesktopError, match="content"):
        session._see("viewer")
    clicked = []
    session._click_at = lambda x, y, count=1: clicked.append((x, y))
    with pytest.raises(DesktopError, match="ask the user"):
        session._point(rows[3]["id"], 500, 500, 1)
    session._point(rows[0]["id"], 500, 500, 1)
    assert clicked == [(34, 12)]  # centre of the zoom-in button in screen pixels


def test_an_app_with_few_controls_gets_a_vision_hint():
    from raven_agent.desktop import Window
    session = object.__new__(DesktopSession)
    session.generation, session.identities, session.identity_window, session.public = 0, {}, None, {}
    session._foreground = lambda: Window(1, 2, "Game")
    session.vision = object()
    session._read_ui = lambda: {"app": "Game", "editable_focused": False,
                                "items": [_control(1, "minimize"), _control(2, "close")]}
    assert "hint" in session._look(changes=False)["desktop_observation"]
    session._read_ui = lambda: {"app": "Calc", "editable_focused": False,
                                "items": [_control(i, str(i)) for i in range(5)]}
    assert "hint" not in session._look(changes=False)["desktop_observation"]


def test_check_text_matches_whole_words_and_numbers_only():
    from raven_agent.desktop import _whole
    assert _whole("84").search("Display is 84") and _whole("84").search("Result: 84.")
    assert not any(_whole("84").search(t) for t in ("184", "63,084", "84.5", "848", "1,284"))
    assert _whole("Saved").search("File saved") and not _whole("save").search("File saved")


def test_takeover_cursor_is_an_opaque_arrow_with_its_tip_at_the_hotspot():
    from raven_agent import cursor
    img = cursor.image(32)
    assert img.size == (32, 32) and img.mode == "RGBA"
    assert img.getpixel((31, 31))[3] == 0  # outside the arrow stays transparent
    r, g, b, a = img.getpixel((8, 12))  # inside the body: Raven's orange
    assert a == 255 and r > 200 and 120 < g < 190 and b < 90
    assert img.getpixel((cursor.TIP, cursor.TIP))[3] > 0  # the hotspot is on the drawn tip


def test_watch_hands_the_pointer_back_before_pausing_or_stopping(monkeypatch):
    from raven_agent import desktop
    log = []
    monkeypatch.setattr(desktop.cursor, "take", lambda: log.append("take"))
    monkeypatch.setattr(desktop.cursor, "release", lambda: log.append("release"))
    monkeypatch.setattr(desktop.overlay, "driving", lambda on: log.append(f"halo {on}"))
    hooks = {}

    def fake_watch(on_pause, on_stop):
        hooks.update(pause=on_pause, stop=on_stop)
        return lambda: log.append("unhook")
    monkeypatch.setattr(desktop.takeover, "watch", fake_watch)
    session = object.__new__(DesktopSession)
    unwatch = session.watch(lambda: log.append("paused"), lambda: log.append("stopped"))
    assert log == ["take", "halo True"]
    hooks["pause"]()
    assert log[2:] == ["release", "halo False", "paused"]  # the user's pointer is back before the task pauses
    unwatch()
    assert log[5:] == ["release", "halo False", "unhook"]


APPS_FIXTURE = [{"Name": n, "AppID": i} for n, i in [
    ("Google Chrome", "Chrome"), ("Notepad", "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"),
    ("Notepad++", r"{6D809377-6AF0-444B-8957-A3773F02200E}\Notepad++\notepad++.exe"), ("Word", "Microsoft.Office.WINWORD.EXE.15"),
    ("WordPad", "WordPad"), ("Settings", "windows.immersivecontrolpanel_cw5n1h2txyewy!microsoft.windows.immersivecontrolpanel"),
    ("Windows PowerShell", r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"),
    ("Command Prompt", r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\cmd.exe"), ("Claude", "Claude")]]


def test_launch_matches_the_app_the_user_means():
    from raven_agent.desktop import match_app
    assert match_app("notepad", APPS_FIXTURE)["Name"] == "Notepad"  # exact beats Notepad++
    assert match_app("  WORD ", APPS_FIXTURE)["Name"] == "Word"  # exact beats WordPad, case and spaces ignored
    assert match_app("chrome", APPS_FIXTURE)["Name"] == "Google Chrome"  # whole word inside the name
    assert match_app("word", APPS_FIXTURE[:1] + APPS_FIXTURE[4:5])["Name"] == "WordPad"  # prefix when no exact name


@pytest.mark.parametrize("name", ["settings", "powershell", "command prompt", "claude"])
def test_launch_refuses_shells_settings_and_other_agents(name):
    from raven_agent.desktop import DesktopError, match_app
    with pytest.raises(DesktopError, match="does not open"):
        match_app(name, APPS_FIXTURE)


def test_launch_names_close_matches_when_nothing_fits():
    from raven_agent.desktop import DesktopError, match_app
    with pytest.raises(DesktopError, match="No installed app.*Close matches: Notepad"):
        match_app("notepad 3", APPS_FIXTURE)


def test_focus_on_an_app_name_that_is_not_open_launches_it():
    session = object.__new__(DesktopSession)
    session.windows = {}
    session._list = lambda: {"windows": []}
    opened = []
    session._launch = lambda name: opened.append(name)
    session._focus("Paint")
    assert opened == ["Paint"]
    from raven_agent.desktop import DesktopError
    with pytest.raises(DesktopError, match="stale"):
        session._focus("w3_2")  # an old window ID is not an app name


def test_a_plan_can_start_by_launching_an_app():
    session, ran = _planned_session([{"status": "succeeded"}, {"status": "succeeded"}])
    session._plan([{"action": "launch", "app": "Paint"}, {"action": "type", "text": "hi"}])
    assert ran[0] == ("desktop_launch", {"app": "Paint"})
