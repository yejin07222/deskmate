"""칸 버튼 줄 (PLAN.md ⑩-2). 관리 정도, 보기 방식.

약속: <div class="row"><span class="name">이름</span><span class="seg">폼마다 <button class="seg [on]">칸</button></span></div>
"""
import re

import pytest

from test_edit import app, post  # noqa: F401  (app 은 fixture)
from ui_helpers import get, press


def seg(text, name):
    """[(칸 이름, 고른 칸인지)]. 없으면 None."""
    row = re.search(rf'<div class="row"><span class="name">{re.escape(name)}</span>'
                    r'<span class="seg">(.*?)</span></div>', text, re.S)
    if not row:
        return None
    return [(label, bool(on)) for on, label in re.findall(
        r'<button class="seg( on)?">([^<]*)</button>', row[1])]


def test_level_row(app, store):
    text = get(app)
    assert seg(text, "관리 정도") == [("조용히", True), ("보통", False), ("빡빡하게", False)]
    assert "관리 정도:" not in text
    assert press(app, text, r'<button class="seg">보통</button>') == 303
    assert seg(get(app), "관리 정도") == [("조용히", False), ("보통", True), ("빡빡하게", False)]


def test_view_row(app, store):
    text = get(app)
    assert seg(text, "보기 방식") == [("목록", True), ("아이콘", False)] and "보기 방식:" not in text
    assert press(app, text, r'<button class="seg">아이콘</button>') == 303
    assert seg(get(app), "보기 방식") == [("목록", False), ("아이콘", True)]


def test_look():
    from deskmate import page

    on = re.search(r"button\.seg\.on\{([^}]*)\}", page.STYLE)[1]
    assert "var(--button)" in on and "var(--button_text)" in on
    assert re.search(r"\.seg\{[^}]*display:flex", page.STYLE) and ".row{" in page.STYLE
