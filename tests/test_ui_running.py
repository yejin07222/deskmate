"""지금 하는 일 줄의 버튼 (PLAN.md ⑩-6). [시작] 대신 "하는 중", 누르면 [끝내기]와 같다."""
import re

from stage3 import add_todo, start, started
from test_edit import app, page  # noqa: F401  (app 은 fixture)
from ui_helpers import press


def rows(text):
    return re.findall(r'<li class="todo[^"]*">.*?</li>', text, re.S)


def test_running_row_button(app, store, clock):
    other = add_todo(store, "다른 가짜 일")
    key = add_todo(store, "하는 가짜 일")
    start(store, key, clock)
    text = page(app)
    (current,) = [r for r in rows(text) if "하는 가짜 일" in r]
    assert "▶" in current and '<button class="go on">하는 중</button>' in current
    assert 'action="/finish"' in current and f'value="{key}"' in current
    assert ">시작</button>" not in current
    (idle,) = [r for r in rows(text) if "다른 가짜 일" in r]
    assert ">시작</button>" in idle and "하는 중" not in idle and f'value="{other}"' in idle


def test_pressing_it_finishes(app, store, clock):
    key = add_todo(store, "하는 가짜 일")
    start(store, key, clock)
    assert press(app, page(app), r'<button class="go on">하는 중</button>') == 303
    assert started(store) is None
    text = page(app)
    assert "하는 중</button>" not in text and ">시작</button>" in text


def test_look():
    from deskmate import page as css

    on = re.search(r"button\.go\.on\{([^}]*)\}", css.STYLE)[1]
    assert "border" in on and "var(--panel)" in on
