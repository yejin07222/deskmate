"""DeskMate 창이 맨 앞인 시간은 기록 제외 (PLAN.md). 가짜 데이터만."""
from datetime import timedelta

import pytest

from conftest import T0, db_bytes, run_ticks
from stage3 import Opener, activity, add_todo, audio, front, start, started
from stage5 import config

OWN = ("msedge.exe", "DeskMate")


def records(store):
    return store.records_between(T0 - timedelta(hours=1), T0 + timedelta(hours=1))


def status(cfg, store, clock):
    from deskmate import web

    app = web.App(store, cfg, clock, Opener(), lambda: ())
    return app._status_text()


@pytest.mark.parametrize("app, title", [OWN, ("whale.exe", "DeskMate - Whale")])
def test_nothing_stored(recorder, probe, clock, store, data_dir, app, title):
    """O-1"""
    probe.audio = audio("가짜플레이어.exe")
    front(probe, app, title)
    run_ticks(recorder, clock, 3)
    assert [(r.app, r.title, r.presence, r.audio) for r in records(store)] == [
        ("", None, "excluded", ())] * 3
    assert [a.category for a in activity(store)] == [None] * 3
    assert "가짜플레이어".encode() not in db_bytes(data_dir)


def test_same_name_elsewhere_is_recorded(recorder, probe, clock, store):
    """O-1"""
    front(probe, "code.exe", "DeskMate - Visual Studio Code")
    run_ticks(recorder, clock, 1)
    assert records(store)[0].title == "DeskMate - Visual Studio Code"


def test_started_task_kept_and_not_counted(recorder, probe, clock, store):
    """O-2"""
    key = add_todo(store)
    start(store, key, clock)
    front(probe, *OWN)
    run_ticks(recorder, clock, 240)  # 20분
    assert started(store) == key and store.task_ticks(key, clock.now()) == []


def test_no_rest_or_suggestion(data_dir, store, probe, clock):
    """O-2"""
    from deskmate import coach
    from deskmate.recorder import Recorder
    from stage5 import Alerts

    cfg = config(data_dir)
    add_todo(store)
    coach.set_level(store, "strict")
    alerts = Alerts()
    teller = coach.Coach(store, cfg, clock, notify=alerts, opener=Opener())
    recorder = Recorder(cfg, store, probe, clock)
    front(probe, *OWN)
    for _ in range(240):
        recorder.tick()
        teller.tick()
        clock.advance(5)
    assert alerts.sent == []
    assert teller._context(clock.now(), None).rest_sec == 0


@pytest.mark.parametrize("title, words", [("Netflix", "쉬는 중"), ("가짜 강의 자료", "공부 중")])
def test_status_keeps_previous(cfg, recorder, probe, clock, store, title, words):
    """O-3"""
    front(probe, "whale.exe", title)
    run_ticks(recorder, clock, 3)
    assert status(cfg, store, clock) == words
    front(probe, *OWN)
    run_ticks(recorder, clock, 60)  # 5분
    assert status(cfg, store, clock) == words


def test_excluded_word_still_says_excluded(data_dir, store, probe, clock):
    """O-3"""
    from deskmate.recorder import Recorder

    cfg = config(data_dir, exclude_words=("SecretApp",))
    recorder = Recorder(cfg, store, probe, clock)
    front(probe, "whale.exe", "Netflix")
    run_ticks(recorder, clock, 2)
    front(probe, "SecretApp.exe", "x")
    run_ticks(recorder, clock, 2)
    assert status(cfg, store, clock) == "기록 제외"


def test_status_without_earlier_record(cfg, recorder, probe, clock, store):
    """O-3"""
    front(probe, *OWN)
    run_ticks(recorder, clock, 3)
    assert status(cfg, store, clock) == "기록 없음"
