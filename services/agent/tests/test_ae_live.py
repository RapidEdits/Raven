"""D077: the ExtendScript check for live After Effects scripts."""
import pytest
from raven_agent.after_effects_live import NEEDS_USER, _wrap, check

ALLOWED = [
    "var c = app.project.items.addComp('Intro', 1920, 1080, 1, 10, 30);\nvar t = c.layers.addText('Hello');\nresult = c.name;",
    "var c = app.project.activeItem; var p = c.layer(1).property('Position');\np.setValueAtTime(0, [0, 540]); p.setValueAtTime(2, [1920, 540]);",
    "var s = 'a-b'.replace('-', ' '); var l = app.project.activeItem.layers; for (var i = 1; i <= l.length; i++) { l[i].name = s + i; }",
]
BLOCKED = {
    "shell": "system.callSystem('calc')",
    "file": "var f = new File('C:/x.txt'); f.open('w');",
    "eval": "eval('1')",
    "dollar": "$.evalFile('x.jsx')",
    "include": "#include 'x.jsx'",
    "save": "app.project.save()",
    "render": "app.project.renderQueue.render()",
    "this": "this.x = 1",
    "constructor": "[].constructor.constructor('return 1')()",
    "built name": "var g = app; g['sys' + 'tem'];",
    "string key": "app['project']",
    "prefs": "app.preferences.savePrefAsLong('a','b',1)",
    "import": "app.project.importFile(x)",
    "dunder": "var __proto__ = 1",
}


@pytest.mark.parametrize("code", ALLOWED)
def test_allowed(code):
    assert check(code) is None


@pytest.mark.parametrize("name", sorted(BLOCKED))
def test_blocked(name):
    reason = check(BLOCKED[name])
    assert reason and not reason.startswith(NEEDS_USER), name


def test_deleting_needs_the_user():
    assert check("app.project.activeItem.layer(1).remove();").startswith(NEEDS_USER)


def test_banned_words_inside_strings_or_comments_are_fine():
    assert check("// do not save or render\nvar t = app.project.activeItem.layers.addText('save the file');") is None


def test_wrapper_writes_only_raven_temp_file(tmp_path):
    out = tmp_path / "r.txt"
    wrapped = _wrap("result = 1;", out)
    assert out.as_posix() in wrapped and "beginUndoGroup('Raven')" in wrapped
    assert wrapped.splitlines()[5] == "result = 1;"  # user line 1 is wrapper line 6: errors subtract 5
