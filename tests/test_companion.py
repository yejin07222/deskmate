"""17 — 작업 동반. 프로그램 이름은 임의의 가짜 이름."""
import pytest

from stage3 import add_todo, audio, front, start
from stage5 import config, rows
from stage6 import APP, make_recorder, results, watch

WORK = "가짜 보고서 작성 - Word"
CHAT, TUNES = "zzqchat.exe", "qqvtunes.exe"


@pytest.fixture
def setup(data_dir, store, probe, clock):
    cfg = config(data_dir)
    key = add_todo(store)
    recorder = make_recorder(cfg, store, probe, clock)
    start(store, key, clock)
    return cfg, key, recorder


def marks(data_dir):
    return set(rows(data_dir, "companions", "app, reason"))


def test_sound(setup, data_dir, store, probe, clock):
    _, key, recorder = setup
    probe.audio = audio(TUNES)
    watch(recorder, probe, clock, WORK, 120)
    assert marks(data_dir) == {(TUNES, "sound")}
    assert results(store, clock, WORK) == {("task", key)}


def visit(recorder, probe, clock, times):
    for _ in range(times):
        watch(recorder, probe, clock, WORK, 60)
        watch(recorder, probe, clock, "가짜 대화", 15, app=CHAT)
    watch(recorder, probe, clock, WORK, 60)


def test_repeated_short_switch(setup, data_dir, store, probe, clock):
    _, key, recorder = setup
    visit(recorder, probe, clock, 2)
    assert marks(data_dir) == {(CHAT, "switch")}
    assert results(store, clock, "가짜 대화") == {("task", key)}  # 시간은 할 일로


def test_one_switch_is_not_enough(setup, data_dir, probe, clock):
    _, _, recorder = setup
    visit(recorder, probe, clock, 1)
    assert marks(data_dir) == set()


def test_work_stopped(setup, data_dir, probe, clock):
    _, _, recorder = setup
    watch(recorder, probe, clock, WORK, 60)
    probe.audio = audio(TUNES)
    watch(recorder, probe, clock, "가짜 재생 목록", 600, app=TUNES)
    assert marks(data_dir) == set()


def test_not_working_no_marks(data_dir, store, probe, clock):
    recorder = make_recorder(config(data_dir), store, probe, clock)
    probe.audio = audio(TUNES)
    watch(recorder, probe, clock, "가짜 영상 모음", 300)
    assert marks(data_dir) == set()


def test_answered_rest_not_marked_by_switch(setup, data_dir, store, probe, clock):
    from deskmate import coach, session

    from stage3 import Opener
    from stage5 import Alerts

    cfg, key, recorder = setup
    session.stop(store)
    teller = coach.Coach(store, cfg, clock, notify=Alerts(), opener=Opener(),
                         judge=recorder.judge)
    front(probe, CHAT, "가짜 대화")
    for _ in range(30):
        recorder.tick()
        teller.tick()
        clock.advance(5)
    (row,) = [r for r in store.suggestions() if r["kind"] == "classify"]
    assert coach.react(store, cfg, row["id"], "other", clock.now(), (), Opener(), choice="rest")

    start(store, key, clock)
    visit(recorder, probe, clock, 3)
    assert not any(app == CHAT for app, _ in marks(data_dir))
