"""위 칸의 할 일 추측 (PLAN.md 라). 가짜 데이터만."""
import re

from stage3 import add_todo, started
from stage5 import seed_activity
from test_edit import app, page, post  # noqa: F401  (app 은 fixture)


def top(app):
    return re.search(r'<section id="top".*?</section>', page(app), re.S)[0]


def test_known_todo(app, store, clock):
    key = add_todo(store, "가짜 <과제>")
    seed_activity(store, clock.now(), 1, "task", key)
    box = top(app)
    assert "가짜 &lt;과제&gt; 하는 중인 것 같아요" in box and ">이걸로 시작</button>" in box
    assert "00:00:00" not in box and "지금 하는 일 없음" not in box
    assert 'action="/start"' in box and f'value="{key}"' in box
    assert post(app, "/start", key=key) == 303 and started(store) == key
    assert "것 같아요" not in top(app)


def test_unknown_todo(app, store, clock):
    seed_activity(store, clock.now(), 1, "task", None)
    box = top(app)
    assert "<p>할 일 중인 것 같아요</p>" in box and "이걸로 시작" not in box
