"""왜?와 이번 주에 배운 것 (PLAN.md ⑤-2). 가짜 데이터만.

약속: weekly.lines(store, cfg, now) -> [줄], POST /weekly (닫기), 설정 화면의 "이번 주에 배운 것",
결정 기록 action "auto_start"/"auto_remove". [왜?]는 <details class="why"><summary>왜?</summary>이유.
"""
from datetime import timedelta

import pytest

from conftest import T0
from stage3 import add_todo, started
from stage5 import at, rows, routine_row
from test_auto_start import FIVE, NAMED, work
from test_edit import app, page, post, request  # noqa: F401  (app 은 fixture)
from test_env_remove import REPORT, history, todo  # noqa: F401  (todo 는 fixture)
from test_routine_auto import game, run  # noqa: F401  (game 은 fixture)


def why(reason):
    return f'<summary>왜?</summary>{reason}</details>'


def test_why_suggestion(app, store, clock):
    from deskmate.store import to_text

    number = store.add_suggestion(ts=to_text(clock.now()), kind="rest", situation="x", target=None,
                                  action="notify", level="quiet", message="가짜 제안",
                                  delivery="sent")
    store.add_decision(clock.now(), "{}", "notify", "마감 4일 · 지난 3일 이 시간에 함", number)
    assert why("마감 4일 · 지난 3일 이 시간에 함") in page(app)


def test_why_auto_open(app, store, data_dir, clock, game):
    store.set_routine_auto(1, True)
    run(store, data_dir, clock)
    assert why("자동으로 켜기: routine:1") in page(app)


def test_why_auto_start(store, probe, clock, recorder, data_dir):
    from deskmate import web
    from stage3 import Opener

    key = add_todo(store)
    work(probe, recorder, clock, ticks=FIVE + 1)
    assert started(store) == key
    assert ("auto_start", "5분 넘게 같은 할 일로 분류됨") in rows(data_dir, "decisions",
                                                              "action, reason")
    app = web.App(store, _cfg(data_dir), clock, Opener(), lambda: ())
    assert why("5분 넘게 같은 할 일로 분류됨") in page(app)


def _cfg(data_dir):
    from stage5 import config

    return config(data_dir)


def test_why_auto_remove(app, store, data_dir, todo):
    history(store, todo, REPORT, (True, True))
    text = page(app)
    assert "자동으로 뺐어요 ↺" in text
    assert why("최근 3번 중 2번 1분 안에 닫음") in text
    assert ("auto_remove", "최근 3번 중 2번 1분 안에 닫음") in rows(data_dir, "decisions",
                                                                  "action, reason")


def seed_week(store, now):
    store.add_launch(now - timedelta(days=10), "start", "my:1", [("ours", ("file", "old.docx"), "ok")])
    store.add_launch(now - timedelta(days=2), "start", "my:1",
                     [("ours", ("file", "old.docx"), "ok"), ("ours", ("file", "new.docx"), "ok"),
                      ("ours", ("program", "new.exe"), "ok")])
    store.add_launch(now - timedelta(days=1), "start", "my:2",
                     [("ours", ("web", "https://a.example"), "ok")])
    store.add_routine(routine_row(id=1, found_ts=(now - timedelta(days=2)).isoformat(),
                                  answered_ts=(now - timedelta(days=1)).isoformat()))
    store.add_routine(routine_row(id=2, value="old.exe",
                                  found_ts=(now - timedelta(days=10)).isoformat(),
                                  answered_ts=(now - timedelta(days=9)).isoformat()))
    for back, reaction in ((1, "accept"), (1, "accept"), (2, "accept"), (2, "refuse"), (3, "later"),
                           (12, "accept")):
        when = now - timedelta(days=back)
        number = store.add_suggestion(ts=when.isoformat(), kind="rest", situation="x", target=None,
                                      action="notify", level="quiet", message="m", delivery="sent")
        store.react(number, reaction, when, "start")
    store.ask_similar("my:2", "my:1", "[]", now - timedelta(days=3))
    store.answer_similar("my:2", True, now - timedelta(days=1))
    store.ask_similar("my:3", "my:1", "[]", now - timedelta(days=30))
    store.answer_similar("my:3", True, now - timedelta(days=29))


LINES = ["새로 배운 작업 환경: 할 일 2개 · 창 3개", "반복 일: 찾음 1 · 확인 1",
         "제안 수락 3/4 (75%) · 관리 정도 더", "비슷한 이름 물려받기: 1"]


def test_week_lines(store, cfg, clock):
    from deskmate import weekly

    assert weekly.lines(store, cfg, clock.now()) == []
    seed_week(store, clock.now())
    assert weekly.lines(store, cfg, clock.now()) == LINES


def test_settings_section(app, store, clock):
    seed_week(store, clock.now())
    text = request(app, "GET", "/settings")[2].decode("utf-8")
    assert "이번 주에 배운 것" in text and all(line in text for line in LINES)


def test_monday_once(app, store, clock):
    clock.advance(5 * 86400)  # 월요일
    assert clock.now().weekday() == 0
    seed_week(store, clock.now())
    assert 'class="weekly"' in page(app) and LINES[0] in page(app)
    assert post(app, "/weekly") == 303
    assert 'class="weekly"' not in page(app)
    clock.advance(86400)
    assert 'class="weekly"' not in page(app)


def test_not_other_days(app, store, clock):
    seed_week(store, clock.now())
    assert 'class="weekly"' not in page(app)
