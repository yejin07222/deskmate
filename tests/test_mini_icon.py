"""미니 아이콘 (PLAN.md ⑥-2). 실제 창과 tkinter는 쓰지 않는다.

약속: mini.wanted(상태) -> (main 을 숨길지, 아이콘을 띄울지), mini.state(store), mini.timer_text(store, now),
mini.icon_path(store), mini.load_pos(폴더)/save_pos(폴더, (x, y)), mini.on_top(store),
mini.start(run=, pid=, python=), POST /mini/top (on=0|1).
"""
import re
from pathlib import Path

import pytest

from stage3 import add_todo, start
from test_edit import app, page, post, request  # noqa: F401  (app 은 fixture)


@pytest.mark.parametrize("state, expected", [
    ("none", (False, False)), ("normal", (False, False)),
    ("minimized", (True, True)), ("hidden", (False, True))])
def test_wanted(state, expected):
    from deskmate import mini

    assert mini.wanted(state) == expected


def test_state_dot(store, clock):
    from deskmate import control, mini

    assert mini.state(store) == "rec"
    control.set_hand_study(store, True)
    assert mini.state(store) == "study"
    control.set_paused(store, True, clock.now())
    assert mini.state(store) == "pause"


def test_timer(store, clock):
    from deskmate import mini

    assert mini.timer_text(store, clock.now()) == ""
    start(store, add_todo(store), clock)
    clock.advance(671)
    assert mini.timer_text(store, clock.now()) == "00:11:11"


def test_icon_path(store):
    from deskmate import mini

    default = mini.icon_path(store)
    assert default.name == "tray_rec_32.png" and default.is_file()
    store.icons_dir.mkdir(parents=True)
    (store.icons_dir / "app_rec.ico").write_bytes(b"x")
    assert mini.icon_path(store) == store.icons_dir / "app_rec.ico"


def test_position(tmp_path):
    from deskmate import mini

    assert mini.load_pos(tmp_path) is None
    mini.save_pos(tmp_path, (120, 80))
    assert mini.load_pos(tmp_path) == (120, 80)
    for text in ("", "{", "[1]", '["a", 2]', "[-32000, -32000]", "[1, 2, 3]"):
        (tmp_path / "mini.json").write_text(text, encoding="utf-8")
        assert mini.load_pos(tmp_path) is None


def test_on_top_setting(app, store):
    from deskmate import mini

    assert mini.on_top(store) is True
    assert post(app, "/mini/top", on="0") == 303 and mini.on_top(store) is False
    text = request(app, "GET", "/settings")[2].decode("utf-8")
    assert re.search(r'role="switch" aria-checked="false"><span class="name">미니 아이콘 항상 맨 앞에', text)
    assert post(app, "/mini/top", on="1") == 303 and mini.on_top(store) is True
    assert post(app, "/mini/top", on="x") == 400


@pytest.mark.parametrize("app_name, title, own", [
    ("pythonw.exe", "DeskMate 미니", True), ("python.exe", "DeskMate 미니", True),
    ("notepad.exe", "DeskMate 미니", False), ("pythonw.exe", "DeskMate 미니 메모", False)])
def test_own_window(app_name, title, own):
    from deskmate import windows

    assert windows.is_own_window(app_name, title) is own


def test_start_command():
    from deskmate import mini

    calls = []
    mini.start(run=lambda argv, **kw: calls.append(argv), pid=123, python="py")
    assert calls == [["py", "-m", "deskmate.mini", "--parent", "123"]]
