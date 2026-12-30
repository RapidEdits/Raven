"""D100: the light around Raven's pointer, and the pointer's hand-like travel."""

import math
import types

import pytest

from raven_agent import aura
from raven_agent.desktop import DesktopError, DesktopSession, _way


def test_the_light_is_premultiplied_orange_and_gone_when_hidden():
    picture = aura.frame()
    assert picture.shape == (240, 240, 4) and (picture[..., :3] <= picture[..., 3:]).all()
    b, g, r, a = picture[140, 129]
    assert r > g > b and a > 0 and picture[0, 0, 3] == 0
    assert aura.frame(show=0.0).max() == 0


def test_the_light_trails_behind_gathers_on_a_press_and_rings_on_a_click():
    rest, moving = aura.frame()[..., 3].astype(int), aura.frame(lag=(-60, 0))[..., 3].astype(int)
    assert moving[129, 85] > rest[129, 85] and moving[129, 175] <= rest[129, 175] + 1
    assert aura.frame(press=1.0)[129, 129, 3] > rest[129, 129]
    assert aura.frame(ripples=((0.0, 0.0, 0.5),))[..., 3].astype(int).sum() > rest.sum()


@pytest.mark.parametrize("end", [(900, 500), (100, 101), (-1500, 40), (100, 900)])
def test_travel_starts_and_lands_softly_and_scales_with_speed(end):
    way = _way((100, 100), end, "balanced")
    if math.dist((100, 100), end) < 3:
        assert way == []
        return
    steps = [math.dist(a, b) for a, b in zip([(100, 100), *way], [*way, end])]
    assert steps[0] < max(steps) / 3 and steps[-1] < max(steps) / 3
    assert len(_way((100, 100), end, "fast")) < len(way) < len(_way((100, 100), end, "deliberate")) < 200


def session(at, fails=False):
    s, seen = object.__new__(DesktopSession), []

    def get(p):
        p._obj.x, p._obj.y = at
        return 1

    def put(x, y):
        at[:] = x, y
        seen.append((x, y))
        return not fails
    s.user, s.speed, s._check_input = types.SimpleNamespace(GetCursorPos=get, SetCursorPos=put), "fast", lambda: None
    return s, seen


def test_a_glide_ends_on_the_target():
    s, seen = session([10, 10])
    s._glide(300, 200)
    assert len(seen) > 5 and seen[-1] == (300, 200)


def test_a_glide_stops_when_the_task_is_stopped():
    s, seen = session([10, 10])

    def check():
        if len(seen) == 3:
            raise DesktopError("stopped")
    s._check_input = check
    with pytest.raises(DesktopError, match="stopped"):
        s._glide(900, 900)
    assert len(seen) == 3
