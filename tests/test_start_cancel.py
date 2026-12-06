"""시작 취소 (PLAN.md ⑩-8). 가짜 데이터만. 실제 창은 열거나 닫지 않는다.

약속: POST /cancel (key). 위 칸 [끝내기] 옆 <button>취소</button> 은 시작 5분 안 + 열기 기록이 있을 때만.
store.launches() 는 취소한 열기 기록을 돌려주지 않는다. 결정 기록 action cancel_start, 이유 "시작 취소".
"""
import re
from datetime import timedelta

import pytest

from conftest import T0
from stage3 import add_todo, start, started
from stage5 import config, rows, seed_activity
from test_edit import app, page, post  # noqa: F401  (app 은 fixture)
from ui_helpers import press


def begin(store, clock, source="start", key=None, files=(("file", "a.docx"),)):
    key = key or add_todo(store)
    store.add_launch(clock.now(), source, key, [("ours", item, "ok") for item in files])
    start(store, key, clock)
    return key


def top(app):
    text = page(app)
    return text[text.index('<section id="top">'):text.index("</section>")]


def test_button_only_in_five_minutes(app, store, clock):
    begin(store, clock)
    assert ">취소</button>" in top(app) and ">끝내기</button>" in top(app)
    clock.advance(299)
    assert ">취소</button>" in top(app)
    clock.advance(1)
    assert ">취소</button>" not in top(app) and ">끝내기</button>" in top(app)


def test_no_button_without_launch(app, store, clock):
    start(store, add_todo(store), clock)          # 규칙으로 자동 시작한 일처럼 열기 기록이 없다
    assert ">취소</button>" not in top(app) and ">끝내기</button>" in top(app)


def test_cancel_undoes_the_start(app, store, cfg, clock, data_dir):
    from deskmate import totals

    key = add_todo(store)
    seed_activity(store, clock.now() - timedelta(minutes=50), 5, "task", key)   # 시작 전 시간
    old = store.add_launch(clock.now() - timedelta(hours=1), "start", key,
                           [("ours", ("file", "old.docx"), "ok")])
    begin(store, clock, key=key)
    seed_activity(store, clock.now() + timedelta(minutes=3), 3, "task", key)
    store.link_file(key, "a.docx", clock.now() + timedelta(seconds=30))
    store.link_file(key, "old.docx", clock.now() - timedelta(hours=1))
    store.see_web_tab(key, "whale.exe", "가짜 페이지", "front", clock.now() + timedelta(seconds=40), 60)
    clock.advance(180)
    assert totals.by_task(store, cfg, clock.now())[key][2] == 8 * 60
    assert press(app, page(app), r">취소</button>") == 303
    assert started(store) is None and ">취소</button>" not in top(app)
    assert totals.by_task(store, cfg, clock.now())[key][2] == 5 * 60       # 시작 전 5분만
    assert [r["id"] for r in store.launches()] == [old]
    assert store.task_files() == {"old.docx": {key}} and store.web_tabs(key) == []
    assert ("cancel_start", "시작 취소") in rows(data_dir, "decisions", "action, reason")


def test_not_counted_in_evaluation(app, store, clock):
    from deskmate import evaluate

    key = begin(store, clock, source="start")
    store.add_launch(clock.now() + timedelta(hours=1), "start", key, [("ours", ("file", "b"), "ok")])
    later = clock.now() + timedelta(hours=3)
    assert evaluate._environment(store, later)["launches"] == 2
    assert post(app, "/cancel", key=key) == 303
    assert evaluate._environment(store, later)["launches"] == 1       # 이후 시작 하나는 그대로


def test_cancelled_resume_not_counted(app, store, clock):
    from deskmate import evaluate

    key = begin(store, clock, source="resume")
    later = clock.now() + timedelta(hours=3)
    assert evaluate._resume(store, later)["count"] == 1
    assert post(app, "/cancel", key=key) == 303
    assert evaluate._resume(store, later)["count"] == 0


def test_windows_stay_open(app, store, clock):
    key = begin(store, clock)
    opened = list(app.opener.opened)
    post(app, "/cancel", key=key)
    assert app.opener.opened == opened and not getattr(app.opener, "closed", [])
    assert [i["item"] for i in store.launch_items(1)] == ["a.docx"]    # 기록은 남고 집계에서만 빠진다


def test_refused(app, store, clock):
    key = begin(store, clock)
    assert post(app, "/cancel", key=key, token="x") == 403 and started(store) == key
    assert post(app, "/cancel", key="my:999") == 409 and started(store) == key
    clock.advance(300)
    assert post(app, "/cancel", key=key) == 409 and started(store) == key
