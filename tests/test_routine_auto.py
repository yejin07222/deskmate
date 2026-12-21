"""반복 일 자동으로 켜기 (PLAN.md, 요구사항 47, 48). 실제 실행은 없다.

약속: store.routine_auto() -> {id}, POST /routine/mode (id, mode=ask|auto).
"""
from datetime import timedelta

import pytest

from conftest import T0
from stage3 import Opener, win
from stage5 import config, routine_row, rows, seed_activity
from test_coach import judge_and_finish
from test_edit import page, post


def test_rest_is_candidate(store, cfg):
    from deskmate import routine

    for day in range(1, 4):
        seed_activity(store, T0 - timedelta(days=day), 20, "rest", app="fakegame.exe",
                      title="가짜 게임")
    routine.update(store, cfg, T0)
    assert any(r["value"] == "fakegame.exe" for r in store.routines())


@pytest.fixture
def game(store, tmp_path):
    """확인된 매일 10:00 반복 일. 지금은 꺼져 있고 실행 파일 경로를 안다."""
    exe = tmp_path / "fakegame.exe"
    exe.write_text("")
    window = win("fakegame.exe", "가짜 게임", str(exe))
    store.add_routine(routine_row(id=1, value="fakegame.exe"))
    store.track_windows([(window, None)], T0 - timedelta(days=1), 15)
    store.track_windows([], T0 - timedelta(days=1) + timedelta(seconds=5), 15)
    return window


def run(store, data_dir, clock, windows=(), **cfg):
    from deskmate import coach

    opener, sent = Opener(), []
    judge_and_finish(coach.Coach(store, config(data_dir, **cfg), clock, sent.append, opener,
                                 list_windows=lambda: windows), store, clock)
    return opener.opened, sent


def decisions(data_dir):
    return [tuple(r) for r in rows(data_dir, "decisions", "action, reason")]


def test_default_asks(store, data_dir, clock, game):
    seed_activity(store, clock.now() + timedelta(seconds=5), 1, "rest")
    opened, sent = run(store, data_dir, clock)
    assert opened == [] and sent == ["오늘도 fakegame.exe 할까요?"]


def test_auto_opens_once(store, data_dir, clock, game):
    store.set_routine_auto(1, True)
    opened, sent = run(store, data_dir, clock)
    assert len(opened) == 1 and opened[0].endswith("fakegame.exe")
    assert sent == ["fakegame 켰어요"]
    assert ("open", "자동으로 켜기: routine:1") in decisions(data_dir)
    clock.advance(120)
    assert run(store, data_dir, clock) == ([], [])


@pytest.mark.parametrize("why, reason", [("class", "수업 시간"), ("running", "이미 켜져 있음")])
def test_not_opened(store, data_dir, clock, game, why, reason):
    store.set_routine_auto(1, True)
    extra = {"class_times": ("수 09:30-10:30",)} if why == "class" else {}
    opened, sent = run(store, data_dir, clock, (game,) if why == "running" else (), **extra)
    assert opened == [] and sent == []
    assert ("none", f"자동으로 켜지 않음: {reason} (routine:1)") in decisions(data_dir)
    clock.advance(120)
    assert run(store, data_dir, clock)[0] == []  # 그날은 끝


@pytest.mark.parametrize("minutes, paused", [(-5, False), (20, False), (0, True)])
def test_wrong_time_or_paused(store, data_dir, clock, game, minutes, paused):
    from deskmate import control

    store.set_routine_auto(1, True)
    clock.advance(minutes * 60)
    control.set_paused(store, paused, clock.now())
    assert run(store, data_dir, clock)[0] == []


def test_choose_in_window(store, cfg, clock, game):
    from deskmate import web

    app = web.App(store, cfg, clock, Opener(), lambda: ())
    text = page(app)
    assert 'action="/routine/mode"' in text and "✓ 시간 되면 물어보기" in text
    assert post(app, "/routine/mode", id="1", mode="auto") == 303
    assert store.routine_auto() == {1} and "✓ 자동으로 켜기" in page(app)
    assert post(app, "/routine/mode", id="1", mode="ask") == 303 and store.routine_auto() == set()
    assert post(app, "/routine/mode", id="1", mode="x") == 400
    store.add_routine(routine_row(id=2, value="fakenew.exe", answer=None))
    assert post(app, "/routine/mode", id="2", mode="auto") == 404
    store.set_routine_auto(1, True)
    store.wipe_all()
    assert store.routine_auto() == set()


@pytest.mark.parametrize("busy", ["session", "study"])
def test_busy_asks_instead(store, data_dir, clock, game, busy):
    from deskmate import coach, control

    from stage3 import add_todo, start

    store.set_routine_auto(1, True)
    if busy == "session":
        start(store, add_todo(store), clock)
    else:
        control.set_hand_study(store, True)
    opened, sent = run(store, data_dir, clock)
    assert opened == [] and sent == ["fakegame 시간이에요. 켤까요?"]
    assert ("ask", "자동 켜기 대신 물음: 하는 일 있음 (routine:1)") in decisions(data_dir)
    opener = Opener()
    number = coach.open_suggestions(store, clock.now())[0]["id"]
    assert coach.react(store, config(data_dir), number, "start", clock.now(), (), opener)
    assert opener.opened[0].endswith("fakegame.exe")
