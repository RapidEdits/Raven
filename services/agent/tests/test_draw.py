"""D099: drawing on a canvas, close control names, and whose pointer is in the notch."""

import types

import pytest

from raven_agent import takeover
from raven_agent.desktop import GUIDES, NICKNAMES, PROMPT, START, DesktopError, DesktopSession, NeedsUser, _dense, _outline
from raven_agent.takeover import Notch
from .test_skydive import _planned_session


def session(monkeypatch, **read):
    s = object.__new__(DesktopSession)
    s.speed, s.strokes = "balanced", []
    s.user = types.SimpleNamespace(WindowFromPoint=lambda p: 7, GetAncestor=lambda h, k: 7)
    s._bounds, s._foreground = lambda: (100, 50, 1101, 1051), lambda: types.SimpleNamespace(handle=7)
    s._read_ui = lambda at=None: {"risky": read.get("risky", False)} if at else {"items": read.get("items", [])}
    s._stroke = s.strokes.append
    monkeypatch.setattr(takeover, "notch", Notch())
    return s


def test_shapes_become_pen_strokes():
    assert _outline({"shape": "rectangle", "points": [100, 100, 300, 200]}) == [(100, 100), (300, 100), (300, 200), (100, 200), (100, 100)]
    circle = _outline({"shape": "ellipse", "points": [100, 100, 300, 300]})
    assert circle[0] == (200, 100) and circle[-1] == pytest.approx((200, 100)) and max(x for x, _ in circle) == pytest.approx(300)
    curve = _outline({"shape": "curve", "points": [0, 0, 500, 1000, 1000, 0]})
    assert (500, 1000) in curve and all(0 <= v <= 1000 for p in curve for v in p)
    points = _dense([(0, 0), (100, 0), (100, 50)], 14)
    assert (100, 0) in points and points[-1] == (100, 50)


@pytest.mark.parametrize("shape", [None, {"shape": "line", "points": [1, 2]}, {"shape": "line", "points": [1, 2, 3]},
                                   {"shape": "line", "points": [0, 0, 1001, 5]}, {"shape": "star", "points": [1, 2, 3, 4]},
                                   {"shape": "rectangle", "points": [1, 2, 3, 4, 5, 6]}, {"shape": "line", "points": [0, 0, True, 5]}])
def test_bad_shapes_are_refused(shape):
    with pytest.raises(DesktopError):
        _outline(shape)


def test_drawing_lands_inside_the_window(monkeypatch):
    s = session(monkeypatch)
    s._draw([{"shape": "line", "points": [0, 0, 1000, 1000]}, {"shape": "dot", "points": [500, 500]}])
    assert s.strokes == [[(100, 50), (1100, 1050)], [(600, 550)]]


def test_nothing_is_drawn_when_a_shape_starts_on_a_control_left_to_the_user(monkeypatch):
    shapes = [{"shape": "dot", "points": [900, 900]}, {"shape": "dot", "points": [100, 100]}]
    for read in ({"items": [((0, 150, 100, 250, 200, True, False), {"needs_user": True})]}, {"risky": True}):
        s = session(monkeypatch, **read)
        with pytest.raises(NeedsUser):
            s._draw(shapes)
        assert s.strokes == []


def test_a_plan_can_draw():
    session, ran = _planned_session([{"status": "succeeded"}])
    shapes = [{"shape": "line", "points": [1, 1, 9, 9]}]
    out = session._plan([{"action": "draw", "shapes": shapes}])
    assert ran == [("desktop_draw", {"shapes": shapes})], out


def test_a_part_of_a_name_is_enough_when_only_one_control_has_it():
    s = object.__new__(DesktopSession)
    s.public = {"d1": {"label": "search filters", "clickable": True}, "d2": {"label": "popular", "clickable": True},
                "d3": {"label": "delete video", "clickable": False, "needs_user": True}, "d4": {"label": "play video", "clickable": True}}
    s.controls = dict.fromkeys(s.public)
    assert s._resolve("label:filters") == "d1"
    with pytest.raises(DesktopError, match="play video"):
        s._resolve("label:video")
    with pytest.raises(DesktopError):
        s._resolve("label:delete")


def test_paint_is_known_by_name_and_the_web_is_used_like_a_person():
    assert NICKNAMES["mspaint.exe"] == "Paint" and "desktop_draw" in GUIDES["Paint"]
    assert "results?search_query" not in PROMPT + START and "Popular" in PROMPT


def test_a_press_goes_to_its_own_point_whatever_the_users_mouse_does():
    s, sent = object.__new__(DesktopSession), []
    s.user = types.SimpleNamespace(GetSystemMetrics={76: -1920, 77: -200, 78: 4480, 79: 1640}.get, GetAncestor=lambda h, k: 7,
                                   WindowFromPoint=lambda p: 7)
    s._foreground, s._glide, s._send = lambda: types.SimpleNamespace(handle=7), lambda x, y: None, sent.append
    s._click_now(-37, 911, 2)
    (batch,) = sent  # one batch: Windows puts no other input between its events
    assert [i.data.mouse.flags for i in batch] == [0xC001, 2, 4, 2, 4]
    for x in range(-1920, 2560, 7):  # Windows turns the 0-65535 position back into the very same pixel
        assert s._aim(x, 0).data.mouse.dx * 4480 // 65536 - 1920 == x


def test_a_pointer_at_rest_does_not_hold_the_notch(monkeypatch):
    notch, clock = Notch(), [100.0]
    monkeypatch.setattr(takeover.time, "monotonic", lambda: clock[0])
    assert notch.in_use() is None
    notch.watching = True
    assert notch.in_use() is False
    notch.touched = 100.0
    assert notch.in_use() is True
    clock[0] += takeover.NOTCH_REST_S
    assert notch.in_use() is False
