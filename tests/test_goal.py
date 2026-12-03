"""목표 시간과 오늘 추천 (PLAN.md 7). T0 는 2026-12-02(수) 10:00.

약속: goal.recommend(goal_sec, before_sec, due, now) -> 초 | None
POST /add (goal=시간), POST /goal (key, goal; 비우면 지움). 저장은 todo_goals 테이블.
"""
import re
from datetime import timedelta
from urllib.parse import urlencode

import pytest

from conftest import T0
from lms_fakes import query
from stage3 import Opener
from stage5 import at, seed_activity

H = 3600


@pytest.fixture
def app(cfg, store, clock):
    from deskmate import web

    return web.App(store, cfg, clock, Opener(), lambda: ())


def request(app, method="GET", route="/", **form):
    headers = {"Host": f"127.0.0.1:{app.cfg.web_port}"}
    return app.handle(method, route, headers, urlencode(form).encode())


def post(app, route, **form):
    return request(app, "POST", route, **{"token": app.token, **form})[0]


def page(app):
    return request(app)[2].decode("utf-8")


def row(app, title):
    return next(r for r in re.findall(r'<li class="todo.*?</li>', page(app), re.S) if title in r)


def titles(app):
    return re.findall(r'<span class="title">(.*?)</span>', page(app))


def goals(data_dir):
    return query(data_dir, "SELECT key, minutes FROM todo_goals ORDER BY key")


def add(app, store, title, goal, date="2026-12-11"):
    assert post(app, "/add", title=title, date=date, goal=goal) == 303
    return f"my:{store.tasks()[-1]['id']}"


@pytest.mark.parametrize("goal, before, due, expected", [
    (10 * H, 0, at(23, day=9), 1 * H),          # 10시간 / 10일
    (10 * H, 0, at(23, day=6), 1.5 * H),        # 10/7 -> 올림
    (10 * H, 9.9 * H, at(23, day=9), 0.5 * H),
    (3 * H, 0, at(23), 3 * H),                  # 마감이 오늘
    (3 * H, 3 * H, at(23, day=3), None),
    (3 * H, 0, at(23, day=-1), None),
    (3 * H, 0, None, None),
])
def test_recommend(goal, before, due, expected):
    """P-1"""
    from deskmate import goal as goals_module

    assert goals_module.recommend(goal, before, due, T0) == expected


def test_add_edit_remove(app, store, data_dir):
    """P-2"""
    key = add(app, store, "가짜 목표 일", "10")
    assert goals(data_dir) == [(key, 600)]
    assert 'name="goal"' in page(app) and 'action="/goal"' in row(app, "가짜 목표 일")
    assert post(app, "/goal", key=key, goal="1.5") == 303 and goals(data_dir) == [(key, 90)]
    assert post(app, "/goal", key=key, goal="") == 303 and goals(data_dir) == []
    assert post(app, "/add", title="가짜 목표 없는 일") == 303 and goals(data_dir) == []


@pytest.mark.parametrize("goal", ["0", "-1", "abc", "nan", "inf", "1001"])
def test_bad_goal(app, store, data_dir, goal):
    """P-2"""
    key = add(app, store, "가짜 목표 일", "2")
    assert post(app, "/add", title="가짜 새 일", goal=goal) == 400
    assert post(app, "/goal", key=key, goal=goal) == 400
    assert len(store.tasks()) == 1 and goals(data_dir) == [(key, 120)]


@pytest.mark.parametrize("change, status", [({"token": "x"}, 403), ({"key": "my:999"}, 404)])
def test_goal_refused(app, store, data_dir, change, status):
    """P-2"""
    key = add(app, store, "가짜 목표 일", "2")
    assert post(app, "/goal", **{"key": key, "goal": "3", **change}) == status
    assert goals(data_dir) == [(key, 120)]


def test_shown_and_moves_down(app, store, clock):
    """P-3: 마감이 열흘째인 일도 추천이 있으면 오늘 칸. 채우면 아래로."""
    key = add(app, store, "가짜 목표 일", "10")
    assert post(app, "/add", title="가짜 오늘 마감", date="2026-12-02") == 303
    seed_activity(store, clock.now(), 20, "task", key)
    assert "오늘 1시간 추천 · 20분 함" in row(app, "가짜 목표 일")
    assert titles(app) == ["가짜 오늘 마감", "가짜 목표 일"]
    assert "오늘 (2)" in re.sub(r"<[^>]+>", "", page(app))

    add(app, store, "가짜 먼저 목표", "10", date="2026-12-10")
    assert titles(app) == ["가짜 오늘 마감", "가짜 먼저 목표", "가짜 목표 일"]
    clock.advance(2 * H)
    seed_activity(store, clock.now(), 100, "task", f"my:{store.tasks()[-1]['id']}")
    assert titles(app) == ["가짜 오늘 마감", "가짜 목표 일", "가짜 먼저 목표"]
    assert "met" in row(app, "가짜 먼저 목표")


def test_yesterday_counts(app, store, clock):
    """P-3: 어제까지 한 시간은 뺀다."""
    key = add(app, store, "가짜 목표 일", "10")
    seed_activity(store, clock.now() - timedelta(days=1), 300, "task", key)
    assert "오늘 30분 추천 · 0분 함" in row(app, "가짜 목표 일")


def test_no_due(app, store):
    """P-3"""
    add(app, store, "가짜 마감 없는 목표", "3", date="")
    text = row(app, "가짜 마감 없는 목표")
    assert "목표 3시간 · 누적 0분" in text and "추천" not in text
    assert page(app).index('data-group="long"') < page(app).index("가짜 마감 없는 목표")


def test_wipe_keeps_goal(app, store, data_dir):
    """P-4"""
    key = add(app, store, "가짜 목표 일", "2")
    store.wipe_all()
    assert goals(data_dir) == [(key, 120)]
    store.wipe_all(include_todos=True)
    assert goals(data_dir) == []
