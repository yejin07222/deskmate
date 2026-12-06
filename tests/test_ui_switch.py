"""켜기/끄기 스위치 (PLAN.md ⑩-1). 가짜 데이터만.

약속: <button class="switch [on]" role="switch" aria-checked="true|false"><span class="name">이름</span>
<span class="track"><i class="knob"></i></span></button> 이 폼 안에 한 덩어리. 이름도 스위치도 같은 버튼.
"""
import re

import pytest

from test_edit import app  # noqa: F401  (app 은 fixture)
from ui_helpers import get, press


def state(text, name):
    """스위치의 켜짐 여부. 없으면 None."""
    found = re.search(r'<button class="switch( on)?" role="switch" aria-checked="(true|false)">'
                      rf'<span class="name">{re.escape(name)}</span>'
                      r'<span class="track"><i class="knob"></i></span></button>', text)
    if not found:
        return None
    assert (found[1] is not None) == (found[2] == "true")
    return found[2] == "true"


def test_mini_top_switch(app, store):
    from deskmate import mini

    assert state(get(app), "미니 아이콘 항상 맨 앞에") is True
    assert press(app, get(app), r'role="switch"[^>]*><span class="name">미니 아이콘') == 303
    assert mini.on_top(store) is False and state(get(app), "미니 아이콘 항상 맨 앞에") is False
    assert press(app, get(app), r'role="switch"[^>]*><span class="name">미니 아이콘') == 303
    assert mini.on_top(store) is True and state(get(app), "미니 아이콘 항상 맨 앞에") is True


def test_record_switch(app, store):
    from deskmate import control

    assert state(get(app), "기록") is True
    assert press(app, get(app), r'<span class="name">기록</span>') == 303
    assert control.is_paused(store) and state(get(app), "기록") is False
    assert press(app, get(app), r'<span class="name">기록</span>') == 303
    assert not control.is_paused(store) and state(get(app), "기록") is True


def test_calendar_done_switch(app, store):
    text = get(app, "/calendar")
    assert state(text, "완료 보기") is True and "완료 보기:" not in text
    assert press(app, text, r'<span class="name">완료 보기</span>') == 303
    assert store.get_setting("cal_done") == "0"
    assert state(get(app, "/calendar"), "완료 보기") is False


def test_no_text_toggles_left(app):
    text = get(app)
    assert "미니 아이콘 항상 맨 앞에:" not in text and ">다시 기록</button>" not in text
    assert ">끄기</button>" not in text and ">켜기</button>" not in text


def test_look():
    from deskmate import page

    assert all(values["off"] == "#c9c3bc" for _, values in page.THEMES.values())
    rules = dict(re.findall(r"(\.switch[^{,]*)\{([^}]*)\}", page.STYLE))
    assert "2px solid var(--border)" in rules[".switch .track"]
    assert "var(--off)" in rules[".switch .track"] and "var(--button)" in rules[".switch.on .track"]
    assert "knob" in page.STYLE and " style=" not in page.STYLE
