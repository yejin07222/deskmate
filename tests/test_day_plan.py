"""오늘 계획 (PLAN.md ⑤-1). 가짜 데이터만. 실제 알림은 없다.

약속: plan.build(store, cfg, now, todos) -> [{"start": 분, "minutes": 분, "kind": "todo"|"fixed",
"key", "text": "HH:MM 이름 시간", "why": "…"}], POST /plan (action=accept|close),
store.day_plan(day) -> {"version", "state", "items"} | None.
"""
from datetime import timedelta

import pytest

from conftest import T0
from stage3 import Opener, add_todo
from stage5 import config, routine_row, rows, seed_activity
from test_edit import app, page, post  # noqa: F401  (app 은 fixture)

WORK = dict(work_hours=("14:00-18:00",), class_times=("수 15:00-16:00",))


def todo(store, title, days, goal=None):
    from deskmate import todos

    key = todos.add(store, title, due=(T0 + timedelta(days=days)).strftime("%Y-%m-%dT23:59"))
    if goal:
        store.set_goal(key, goal)
    return key


def build(store, data_dir, now=T0, **cfg):
    from deskmate import plan, todos

    cfg = config(data_dir, **{**WORK, **cfg})
    return plan.build(store, cfg, now, todos.list_todos(store, now=now))


def texts(items):
    return [i["text"] for i in items]


def test_places_around_class_and_routine(store, data_dir):
    store.add_routine(routine_row(id=1, value="fakegame.exe", minute=17 * 60, duration_min=60))
    todo(store, "가짜 기말", 1, goal=240)   # 오늘 추천 2시간: 들어갈 곳이 1시간이라 줄인다
    todo(store, "가짜 숙제", 4)
    todo(store, "가짜 먼 일", 30)             # 7일 밖이고 목표도 없어 뺀다
    assert texts(build(store, data_dir)) == [
        "14:00 가짜 기말 1시간", "16:00 가짜 숙제 1시간", "17:00 fakegame"]


def test_not_in_the_past_or_when_done(store, data_dir, clock):
    from deskmate import todos

    first = todo(store, "가짜 기말", 1)
    todos.set_done(store, todo(store, "가짜 끝난 일", 1), True, T0)
    now = T0.replace(hour=14, minute=32)  # 15:00 수업 전 28분은 30분에 못 미친다
    assert texts(build(store, data_dir, now)) == ["16:00 가짜 기말 1시간"]
    assert first


def test_why(store, data_dir):
    key = todo(store, "가짜 기말", 4, goal=210)
    for back in (1, 2, 3):
        seed_activity(store, T0.replace(hour=14, minute=30) - timedelta(days=back), 20, "task", key)
    item = build(store, data_dir)[0]
    assert item["why"] == "마감 4일 · 오늘 추천 30분 · 지난 3일 이 시간에 함"


def day(store):
    return store.day_plan(str(T0.date()))


def test_shown_once_and_closed(app, store, data_dir, clock):
    app.cfg = config(data_dir, **WORK)
    todo(store, "가짜 기말", 1)
    text = page(app)
    assert "14:00 가짜 기말 1시간" in text and ">이대로 하기</button>" in text
    assert day(store)["state"] == "shown"
    assert post(app, "/plan", action="close") == 303
    assert "14:00 가짜 기말" not in page(app) and day(store)["state"] == "closed"
    clock.advance(6 * 3600)
    assert "가짜 기말 1시간" not in page(app)


def test_replanned_after_class(app, store, data_dir, clock):
    app.cfg = config(data_dir, **WORK)
    todo(store, "가짜 기말", 1)
    page(app)
    clock.advance(6 * 3600 + 20 * 60)  # 16:20, 수업이 끝난 뒤
    assert "16:20 가짜 기말 1시간" in page(app) and "14:00" not in page(app)
    assert day(store)["version"] == 1


def test_accept_alert_and_result(store, data_dir, clock):
    from deskmate import coach, web

    cfg = config(data_dir, **WORK)
    key = todo(store, "가짜 기말", 1)
    app = web.App(store, cfg, clock, Opener(), lambda: ())
    page(app)
    assert post(app, "/plan", action="accept") == 303
    assert day(store)["state"] == "accepted"
    sent = []
    watcher = coach.Coach(store, cfg, clock, sent.append, Opener())
    watcher.tick()
    assert sent == []
    clock.advance(4 * 3600)  # 14:00
    watcher.tick()
    assert sent == ["가짜 기말 할 시간이에요"]
    assert "할 시간이에요" in page(app) and f'value="{key}"' in page(app)
    clock.advance(120)
    watcher.tick()
    assert sent == ["가짜 기말 할 시간이에요"] and store.suggestions() == []
    seed_activity(store, clock.now().replace(hour=14, minute=42), 42, "task", key)
    clock.advance(2 * 3600)
    watcher.tick()
    done = [r[0] for r in rows(data_dir, "decisions", "reason")]
    assert any(f"계획 14:00 {key} 60분 · 실제 42분" in r for r in done)
    assert any(r.startswith("계획 수락") for r in done)
