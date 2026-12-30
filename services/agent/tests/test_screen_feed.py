"""D083: the live whole-screen feed, its blackouts, browser limits and the visible-effect check."""
import base64
import time

import pytest
from PIL import Image, ImageDraw

from raven_agent import desktop, screen
from raven_agent.config import Settings
from raven_agent.desktop import DesktopError, DesktopSession, NeedsUser, Window, _key_risk, _risky

from .conftest import make_client
from .test_agent_loop import ScriptedProvider

BOUNDS = (0, 0, 100, 100)


def test_private_windows_are_black_only_where_they_show():
    vault, editor = ((10, 10, 90, 90), True, True), ((0, 0, 50, 100), False, True)
    assert screen.private_mask([editor], BOUNDS) is None
    behind = screen.private_mask([editor, vault], BOUNDS)  # the editor is in front of the vault's left half
    assert behind.getpixel((30, 50)) == 0 and behind.getpixel((70, 50)) == 255
    front = screen.private_mask([vault, editor], BOUNDS)
    assert front.getpixel((30, 50)) == 255 and front.getpixel((95, 95)) == 0
    glass = ((0, 0, 100, 100), False, False)  # a see-through layer hides nothing, so the vault stays black
    assert screen.private_mask([glass, vault], BOUNDS).getpixel((50, 50)) == 255
    other_monitor = ((-500, 0, -400, 100), True, True)
    assert screen.private_mask([other_monitor], BOUNDS) is None


def _feed(windows, monkeypatch):
    feed = screen.ScreenFeed(lambda: None, {"keepass.exe"})
    monkeypatch.setattr(feed, "monitor", lambda: BOUNDS)
    monkeypatch.setattr(feed, "_windows", windows)
    monkeypatch.setattr(screen.ImageGrab, "grab", lambda **_: Image.new("RGB", (100, 100), "white"))
    return feed


def test_a_browser_hides_the_private_window_behind_it():
    assert screen.solid(0x200100, "chrome.exe") and screen.solid(0x200100, "msedge.exe")
    assert screen.solid(0x100, "notepad.exe")
    assert not screen.solid(0x200100, "other.exe")  # may be see-through: what is behind stays black
    assert not screen.solid(0x280100, "chrome.exe")


def test_no_frame_when_the_windows_are_unknown(monkeypatch):
    def broken():
        raise OSError("no access")
    assert _feed(broken, monkeypatch).grab() is None


def test_a_vault_that_moves_during_the_grab_is_black_in_both_places(monkeypatch):
    places = [[((0, 0, 20, 20), True, True)], [((60, 60, 80, 80), True, True)]]
    image = _feed(lambda: places.pop(0), monkeypatch).grab()
    assert image.getpixel((10, 10)) == image.getpixel((70, 70)) == (0, 0, 0)
    assert image.getpixel((40, 40)) == (255, 255, 255)


def test_private_by_program_title_or_when_unidentified(monkeypatch):
    from pathlib import Path
    feed = screen.ScreenFeed(lambda: None, {"cmd.exe"})
    path = {"value": Path("C:/x/cmd.exe")}
    monkeypatch.setattr(feed, "_path", lambda handle: path["value"])
    assert feed.private(1, "anything")
    path["value"] = Path("C:/x/chrome.exe")
    assert not feed.private(1, "YouTube - Google Chrome") and feed.private(1, "Google Password Manager - Google Chrome")
    path["value"] = None
    assert feed.private(1, "Something") and not feed.private(1, "")


def test_the_model_gets_everything_since_its_last_look(monkeypatch):
    feed, now = _feed(lambda: [], monkeypatch), time.monotonic()
    feed.frames.extend((now - age - 0.5, bytes([age])) for age in range(9, -1, -1))
    assert [f[1][0] for f in feed.recent()] == [1, 0]  # first look: the last two seconds
    feed.looked_at = now - 7
    assert [f[1][0] for f in feed.recent()] == [6, 5, 4, 3, 2, 1, 0]


def test_recording_runs_continuously_and_forgets_everything_when_it_stops(monkeypatch):
    feed = _feed(lambda: [], monkeypatch)
    feed.start()
    deadline = time.monotonic() + 5
    while len(feed.frames) < 3 and time.monotonic() < deadline:
        time.sleep(0.02)
    assert len(feed.frames) >= 3 and feed.latest()[1][:2] == b"\xff\xd8"
    video = screen.clip(list(feed.frames))
    assert video is None or b"ftyp" in base64.b64decode(video)[:16]
    feed.stop()
    assert not feed.frames and feed.latest() is None


def test_small_changes_count_and_noise_does_not():
    a = Image.new("L", (400, 300), 200)
    b = a.copy()
    assert not screen.differs(a, b)
    b.putpixel((5, 5), 100)
    assert not screen.differs(a, b)
    ImageDraw.Draw(b).rectangle((50, 50, 55, 55), fill=0)  # a ticked checkbox
    assert screen.differs(a, b) and screen.differs(None, a)


def test_an_input_without_effect_is_reported_and_a_repeat_more_firmly():
    session = object.__new__(DesktopSession)
    session.changed = False
    same = {"desktop_changes": {"added": [], "changed": [], "removed": [], "unchanged": 4}}
    first = session._effect("desktop_mouse", {"x": 1}, object(), same)
    assert first == {"visible_change": False}
    assert "different" in session._effect("desktop_mouse", {"x": 1}, object(), same)["hint"]
    assert "hint" not in session._effect("desktop_mouse", {"x": 2}, object(), same)
    assert session._effect("desktop_mouse", {"x": 2}, object(), {"desktop_changes": {"added": ["d1"]}}) == {}
    assert session._effect("desktop_mouse", {"x": 2}, None, same) == {}  # screen sharing is off: no claim


def test_web_controls_that_stay_with_the_user():
    assert _risky("button", "Send 5,000 rupees to Asha right now please", True)  # long names count too
    assert _risky("link", "Delete account", True) and _risky("button", "Sign in", True)
    assert not _risky("button", "Sign in", False)
    assert not _risky("link", "How to send a parcel abroad for less money", True)  # a headline
    assert not _risky("button", "Search", True) and not _risky("document", "Send", True)


def test_enter_searches_but_never_submits_a_secret():
    state = {"items": [({}, {"needs_user": True, "label": "reply", "focused": False})], "editable_focused": True}
    assert _key_risk("Enter", {**state, "focused_name": "comment"}, False)
    assert _key_risk("Enter", {**state, "focused_name": "address and search bar"}, False) is None
    assert _key_risk("Enter", {**state, "focused_name": "search", "secret_focused": True}, False)


def _browser_session(monkeypatch, **state):
    session = object.__new__(DesktopSession)
    session.selected, session.observed, session.controls = Window(1, 2, "Google Chrome"), True, {}
    session._in_browser = lambda: True
    session._foreground = lambda: session.selected
    session._listed = lambda window: False
    session.user = type("U", (), {"SetThreadDpiAwarenessContext": lambda *a: None})()
    session._read_ui = lambda **_: {"items": [], "editable_focused": True, "focused_name": "", **state}
    sent = []
    session._send = lambda items: sent.append(items)
    return session, sent


@pytest.mark.parametrize("text", ["javascript:alert(1)", " file:///C:/x", "chrome://settings", "data:text/html,x"])
def test_browser_opens_only_ordinary_addresses(monkeypatch, text):
    session, sent = _browser_session(monkeypatch)
    with pytest.raises(DesktopError, match="ordinary"):
        session._type(text)
    assert not sent


def test_secrets_are_never_typed(monkeypatch):
    session, sent = _browser_session(monkeypatch, secret_focused=True)
    with pytest.raises(NeedsUser):
        session._type("4111111111111111")
    assert not sent


@pytest.mark.parametrize("keys", ["Ctrl+W", "ctrl + shift + delete", "Alt+F4", "Ctrl+Shift+J"])
def test_browser_tabs_and_data_are_safe(monkeypatch, keys):
    session, sent = _browser_session(monkeypatch)
    assert session.execute("desktop_key", {"keys": keys})["status"] == "failed"
    assert not sent


def test_a_risky_point_is_refused_whatever_covers_it(monkeypatch):
    session, sent = _browser_session(monkeypatch, risky="Pay now")
    session._bounds = lambda: (0, 0, 1000, 1000)
    with pytest.raises(NeedsUser, match="Pay now"):
        session._mouse({"action": "click", "x": 5, "y": 5})
    assert not sent


class _Watching:
    """A desktop session whose screen is a fixed picture."""

    def __init__(self, model):
        self.feed = type("Feed", (), {"latest": lambda self: (0.0, b"\xff\xd8live"), "looked_at": time.monotonic()})()

    def watch(self, *_):
        return lambda: None

    def view_screen(self, with_video=True):
        return ["QQ==", "Qg=="], "dmlkZW8=" if with_video else None, "The whole screen."

    def execute(self, name, args):
        return {"status": "succeeded"}


@pytest.mark.parametrize("vision", [True, False])
def test_the_model_sees_the_screen_before_its_first_step(tmp_path, monkeypatch, vision):
    monkeypatch.setattr("raven_agent.tasks.DesktopSession", _Watching)
    model = ScriptedProvider([[("desktop_observe", {})], "Done."])
    with make_client(Settings(data_dir=tmp_path, desktop_control=True, screen_vision=vision), model) as client:
        live = []
        generate = model.generate

        async def watched(request):
            live.append(client.app.state.runner.feed is not None)
            return await generate(request)
        model.generate = watched
        assert client.get("/screen/live").json()["frame"] is None
        chat = client.post("/chats", json={}).json()["id"]
        client.post(f"/chats/{chat}/messages", json={"text": "What is on my screen?", "mode": "desktop"})
        assert live == [vision, vision]
        assert client.app.state.runner.feed is None  # nothing is shared once the task ends
    assert [bool(r.messages[-1].video) for r in model.requests] == [vision, vision]
    assert not any(m.images for r in model.requests for m in r.messages[:-1])  # only the newest look is sent


def test_a_model_that_does_not_read_video_gets_no_clip(tmp_path, monkeypatch):
    monkeypatch.setattr("raven_agent.tasks.DesktopSession", _Watching)
    model = ScriptedProvider(["Done."])
    model.takes_video = False
    with make_client(Settings(data_dir=tmp_path, desktop_control=True, screen_vision=True), model) as client:
        chat = client.post("/chats", json={}).json()["id"]
        client.post(f"/chats/{chat}/messages", json={"text": "What is on my screen?", "mode": "desktop"})
    looked = model.requests[0].messages[-1]
    assert looked.images == ("QQ==", "Qg==") and looked.video is None


def test_live_view_serves_the_newest_frame(tmp_path):
    with make_client(Settings(data_dir=tmp_path), ScriptedProvider([])) as client:
        client.app.state.runner.feed = _Watching(None).feed
        body = client.get("/screen/live").json()
        assert base64.b64decode(body["frame"]) == b"\xff\xd8live" and body["looked_s"] >= 0
        assert client.get("/screen/live", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_open_url_uses_a_new_tab_and_only_web_addresses(monkeypatch):
    session, _ = _browser_session(monkeypatch, focused_name="address and search bar")
    session.user.GetForegroundWindow = lambda: 1
    session._is_browser = lambda handle: True
    session._sample = lambda: None
    session._settle_input = lambda before=None, still=0.0, page=False: None
    done = []
    session._key = done.append
    for bad in ("file:///C:/x", "javascript:alert(1)", "https://user:pw@site.com", "two words", ""):
        with pytest.raises(DesktopError, match="ordinary"):
            session._open_url(bad)
    with pytest.raises(DesktopError, match="own tab"):
        session._type("example.com")  # over the page the user has open
    assert not done
    monkeypatch.setattr(desktop.time, "sleep", lambda s: None)
    typed = []
    session._type = lambda text: typed.append((text, list(done)))
    session._open_url("youtube.com/results?search_query=lofi")
    assert typed == [("https://youtube.com/results?search_query=lofi", ["Ctrl+T"])]
    assert done == ["Ctrl+T", "Delete", "Enter"]


def test_a_page_counts_as_ready_once_it_has_appeared_and_rests(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(screen.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(screen.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    blank, page = Image.new("L", (100, 100)), Image.new("L", (100, 100), 200)
    caret = page.copy()
    caret.paste(0, (0, 0, 2, 10))  # 0.2 percent blinks all the time
    feed = object.__new__(screen.ScreenFeed)

    def ready(appears):
        clock[0] = 0.0
        feed.sample = lambda bounds: blank if clock[0] < appears else (page if int(clock[0] * 10) % 2 else caret)
        return feed.settle_page(lambda: (0, 0, 1, 1), blank), clock[0]

    changed, took = ready(0.5)
    assert changed and 1.6 < took < 2.0  # the caret does not hold it up
    changed, took = ready(1.8)
    assert changed and took > 2.9  # a blank tab is not mistaken for the page
    before, blank = blank, Image.new("L", (100, 100), 60)  # the suggestions close, then nothing for a while
    clock[0] = 0.0
    feed.sample = lambda bounds: blank if clock[0] < 1.8 else page
    assert feed.settle_page(lambda: (0, 0, 1, 1), before) and clock[0] > 2.9
    blank = before
    changed, took = ready(99)
    assert not changed and took < 2.5


def test_unchanged_moments_are_not_sent_and_long_spans_are_thinned():
    still = [(float(i), b"a") for i in range(8)]
    assert screen.key_frames(still) == [(0.0, b"a")]
    busy = [(float(i), bytes([i])) for i in range(40)]
    picked = screen.key_frames(busy)
    assert len(picked) == 12 and picked[0] == busy[0] and picked[-1] == busy[-1]


def test_lost_focus_is_repaired_but_nothing_is_sent_unseen(monkeypatch):
    session, sent = _browser_session(monkeypatch)
    front = {"handle": 99}
    session.user.GetForegroundWindow = lambda: front["handle"]
    session._window = lambda handle: session.selected
    session.windows = {}
    session._focus = lambda ref: front.update(handle=1)
    session._look = lambda changes: {"desktop_observation": {"controls": ["d1 button: play"]}}
    session._mouse = lambda args: sent.append(args)
    session._settle_input = lambda *a, **k: None
    out = session.execute("desktop_mouse", {"action": "click", "x": 1, "y": 1})
    assert out["status"] == "failed" and "in front again" in out["error"]["message"]
    assert out["desktop_observation"]["controls"] and not sent  # it gets the new state, and re-decides
    session.observed = False  # spent by the refusal: Raven reads the app itself instead of refusing forever
    assert session.execute("desktop_mouse", {"action": "click", "x": 1, "y": 1})["status"] == "succeeded"


def test_a_copied_control_row_still_names_the_control():
    session = object.__new__(DesktopSession)
    session.controls = {"d2_41": ()}
    assert session._resolve("d2_41 link: youtube home") == "d2_41"


def test_the_same_failing_call_is_stopped(tmp_path, monkeypatch):
    ran = []

    class Refusing(_Watching):
        def execute(self, name, args):
            ran.append(name)
            return {"status": "failed", "error": {"code": "desktop_control", "message": "no"}}
    monkeypatch.setattr("raven_agent.tasks.DesktopSession", Refusing)
    model = ScriptedProvider([[("desktop_key", {"keys": "Enter"})]] * 10 + ["Blocked: the app refused the key."])
    with make_client(Settings(data_dir=tmp_path, desktop_control=True, screen_vision=True), model) as client:
        chat = client.post("/chats", json={}).json()["id"]
        client.post(f"/chats/{chat}/messages", json={"text": "Press Enter.", "mode": "desktop"})
        reply = client.get(f"/chats/{chat}").json()["messages"][-1]["text"]
    assert len(ran) == 2 and len(model.requests) == 11
    assert not model.requests[-1].tools and "Blocked" in reply


def test_a_task_starts_from_the_window_in_front(monkeypatch):
    session = object.__new__(DesktopSession)
    session.selected = None
    session.user = type("U", (), {"GetForegroundWindow": lambda self: 7})()
    session.feed = type("F", (), {"recent": lambda self: [], "still": lambda self: "whole"})()
    session._window = lambda handle: None  # Raven's own app, or a terminal: never adopted
    session.screen_jpeg = lambda: "window" if session.selected else None
    images, _, note = session.view_screen()
    assert images == ["whole"] and "looking only" in note and session.selected is None
    session._window = lambda handle: Window(handle, 2, "Paint")
    images, _, note = session.view_screen()
    assert images == ["window"] and "Paint window" in note and "had this open" in note
    assert "had this open" not in session.view_screen()[2]


def test_the_controls_of_an_open_app_are_sent_once():
    session, looks = object.__new__(DesktopSession), []
    session.selected, session.identity_window = Window(7, 2, "Calculator"), None
    session.user = type("U", (), {"GetForegroundWindow": lambda self: 7})()

    def look(changes):
        looks.append(changes)
        session.identity_window = session.selected
        return {"desktop_observation": {"controls": ["d1_1 button: Five"]}}

    session._look = look
    session._in_browser = lambda: True
    assert session.first_controls() is None and not looks
    session._in_browser = lambda: False
    assert "d1_1 button: Five" in session.first_controls()
    assert session.first_controls() is None and looks == [False]


def test_coordinates_win_over_an_invented_control_name():
    session = object.__new__(DesktopSession)
    session.controls, session.public, session.observed = {}, {}, True
    session.identity_window = session.selected = Window(1, 2, "Paint")
    ran = []
    session.execute = lambda name, args: ran.append((name, args)) or {"status": "succeeded"}
    session._report = lambda before: {}
    session._plan([{"action": "click", "target_id": "search_button", "x": 5, "y": 6}])
    assert ran == [("desktop_mouse", {"x": 5, "y": 6, "action": "click"})]
