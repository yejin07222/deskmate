"""공부 모드 알아서 끄기 (PLAN.md ⑭). 가짜 데이터만. 실제 알림은 없다.

약속: study_off.MESSAGE, study_off.line(store, now), POST /study_on,
protocol.study_url(registry), notify.show_toast(..., cancel=None, label="취소")
"""
import runpy
import sys
from datetime import timedelta

import pytest

from conftest import ROOT, T0, all_records, run_ticks
from stage3 import Opener, front
from stage5 import config, rows
from test_auto_act import Registry
from test_edit import app, page  # noqa: F401  (app 은 fixture)
from ui_helpers import press

MESSAGE = "공부 모드 껐음 [다시 켜기]"
GAME = ("league of legends.exe", "가짜 게임")
DOC = ("hwp.exe", "가짜 문서")


def on(store):
    from deskmate import control

    return control.is_hand_study(store)


def turn_on(store, probe, recorder, clock, window=DOC):
    from deskmate import control

    control.set_hand_study(store, True)
    front(probe, *window)
    run_ticks(recorder, clock, 2)
    assert on(store)


def reasons(data_dir):
    return [
        reason for action, reason in (tuple(r) for r in rows(data_dir, "decisions",
                                                             "action, reason"))
        if action == "study_off"]


def test_idle_thirty_minutes(store, data_dir, probe, clock, recorder):
    """1"""
    turn_on(store, probe, recorder, clock)
    probe.idle = 29 * 60
    run_ticks(recorder, clock, 1)
    assert on(store)
    probe.idle = 30 * 60
    run_ticks(recorder, clock, 1)
    assert not on(store)
    assert reasons(data_dir) == ["공부 모드를 끔: 입력 없이 30분이 지남"]


@pytest.mark.parametrize("window", [GAME, ("chrome.exe", "Netflix - Chrome")])
def test_rest_app_ten_minutes(store, data_dir, probe, clock, recorder, window):
    """1: 창이 안 읽히는 틱은 끊지 않는다."""
    turn_on(store, probe, recorder, clock)
    front(probe, *window)
    run_ticks(recorder, clock, 60)
    front(probe, "", "")
    run_ticks(recorder, clock, 1)
    front(probe, *window)
    run_ticks(recorder, clock, 59)
    assert on(store)
    run_ticks(recorder, clock, 1)
    assert not on(store)
    assert reasons(data_dir) == ["공부 모드를 끔: 휴식 앱을 10분 넘게 씀"]


def test_short_rest_keeps_it(store, probe, clock, recorder):
    """1"""
    turn_on(store, probe, recorder, clock)
    for _ in range(3):
        front(probe, *GAME)
        run_ticks(recorder, clock, 108)
        front(probe, *DOC)
        run_ticks(recorder, clock, 1)
    assert on(store)


def test_after_sleep(store, data_dir, probe, clock, recorder):
    """1, 2: 잠든 빈칸은 공부가 아니다."""
    turn_on(store, probe, recorder, clock)
    slept = clock.now()
    clock.advance(3600)
    run_ticks(recorder, clock, 1)
    assert not on(store)
    assert reasons(data_dir) == ["공부 모드를 끔: 컴퓨터가 꺼졌거나 잠들었다 켜짐"]
    gap = [r for r in all_records(store) if slept < r.ts < clock.now() - timedelta(seconds=5)]
    assert gap and {r.presence for r in gap} == {"away"}


def test_after_shutdown(cfg, store, probe, clock, recorder):
    """1: 기록기가 새로 켜져도 마지막 기록으로 안다."""
    from deskmate.recorder import Recorder

    turn_on(store, probe, recorder, clock)
    clock.advance(3600)
    Recorder(cfg, store, probe, clock).tick()
    assert not on(store)


def test_pause_is_not_sleep(store, probe, clock, recorder):
    """1"""
    from deskmate import control

    turn_on(store, probe, recorder, clock)
    control.set_paused(store, True, clock.now())
    run_ticks(recorder, clock, 1)
    clock.advance(3600)
    control.set_paused(store, False, clock.now())
    run_ticks(recorder, clock, 2)
    assert on(store)


def test_next_day(store, data_dir, probe, clock, recorder):
    """1"""
    clock.advance((T0.replace(hour=23, minute=59, second=45) - T0).total_seconds())
    turn_on(store, probe, recorder, clock)
    run_ticks(recorder, clock, 2)
    assert not on(store)
    assert reasons(data_dir) == ["공부 모드를 끔: 날짜가 바뀜"]


def slept_off(store, probe, clock, recorder):
    turn_on(store, probe, recorder, clock)
    clock.advance(3600)
    run_ticks(recorder, clock, 1)
    assert not on(store)


def test_told_once_and_back_on(app, store, data_dir, probe, clock, recorder):
    """3"""
    from deskmate import coach, mini, study_off

    slept_off(store, probe, clock, recorder)
    sent = []
    watcher = coach.Coach(store, config(data_dir), clock, sent.append, Opener())
    watcher.tick()
    watcher.tick()
    assert sent.count(MESSAGE) == 1
    assert study_off.line(store, clock.now()) == mini.label_text(store, clock.now()) == MESSAGE
    text = page(app)
    assert "공부 모드 껐음" in text and ">다시 켜기</button>" in text
    assert "컴퓨터가 꺼졌거나 잠들었다 켜짐" in text and "<summary>왜?</summary>" in text
    assert press(app, text, r">다시 켜기<") is not None
    assert on(store) and study_off.line(store, clock.now()) == ""
    assert reasons(data_dir)[-1] == "공부 모드를 다시 켬"
    run_ticks(recorder, clock, 3)
    assert on(store)


def test_shown_for_ten_minutes_after_input(store, probe, clock, recorder):
    """3: 자리에 없는 동안은 남아 있고, 돌아와 10분 뒤 사라진다."""
    from deskmate import study_off

    turn_on(store, probe, recorder, clock)
    probe.idle = 30 * 60
    run_ticks(recorder, clock, 200)
    assert study_off.line(store, clock.now()) == MESSAGE
    probe.idle = 0
    run_ticks(recorder, clock, 1)
    clock.advance(9 * 60)
    assert study_off.line(store, clock.now()) == MESSAGE
    clock.advance(2 * 60)
    assert study_off.line(store, clock.now()) == ""


def test_turning_off_yourself_says_nothing(store, probe, clock, recorder):
    """3"""
    from deskmate import control, study_off

    turn_on(store, probe, recorder, clock)
    control.set_hand_study(store, False)
    run_ticks(recorder, clock, 1)
    assert study_off.line(store, clock.now()) == ""


def test_address_command_and_button(store, data_dir, tmp_path, probe, clock, recorder,
                                    monkeypatch):
    """3"""
    from deskmate import __main__, notify, protocol

    registry = Registry()
    assert protocol.study_url(registry) is None
    protocol.register(registry, "p.exe", "s.pyw")
    command = registry.get(r"Software\Classes\deskmate-study\shell\open\command", "")
    assert command == '"p.exe" "s.pyw" study-on'
    assert protocol.study_url(registry) == "deskmate-study:"
    protocol.unregister(registry)
    assert registry.values == {}

    seen = []
    monkeypatch.setattr(notify.subprocess, "run", lambda *a, **k: seen.append(k["env"]))
    notify.show_toast("deskmate://open", MESSAGE, cancel="deskmate-study:", label="다시 켜기")
    assert (seen[0]["DM_CANCEL"], seen[0]["DM_LABEL"]) == ("deskmate-study:", "다시 켜기")

    slept_off(store, probe, clock, recorder)
    path = tmp_path / "c.toml"
    path.write_text(f"data_dir = '{data_dir}'\n", encoding="utf-8")
    with monkeypatch.context() as patch:
        patch.setattr(__main__, "CONFIG_PATH", path)
        patch.setattr(__main__, "SystemClock", lambda: clock)
        assert __main__.main(["hand-study", "on"]) == 0
    assert on(store) and reasons(data_dir)[-1] == "공부 모드를 다시 켬"

    called = []
    monkeypatch.setattr(__main__, "main", lambda argv=None: called.append(argv) or 0)
    script = str(ROOT / "scripts" / "open_window.pyw")
    monkeypatch.setattr(sys, "argv", [script, "study-on"])
    runpy.run_path(script)
    assert called == [["hand-study", "on"]]
