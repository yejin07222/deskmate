"""요구사항 16 — "시작" 이후의 유지와 종료와 파일 연결. 기록기 틱으로 확인한다."""
import pytest

from conftest import run_ticks
from stage3 import activity, add_todo, front, start, started, tick

TEN_MINUTES = 120  # 틱 수
WORD = ("winword.exe", "report.docx - Word")
NETFLIX = ("chrome.exe", "Netflix - Chrome")
# 아직 연결 안 된 파일. 연결된 파일(report.docx)은 규칙 6에 걸려 유지 여부를 못 가린다.
FRESH = ("winword.exe", "fresh.docx - Word")


def _begin(store, probe, clock, recorder):
    key = add_todo(store)
    start(store, key, clock)
    front(probe, *WORD)
    assert tick(recorder, clock) == ("task", key)
    return key


def _break(probe, recorder, clock, kind, ticks):
    if kind == "rest":
        front(probe, *NETFLIX)
    else:
        front(probe, "explorer.exe", "바탕 화면")
        probe.idle = 600.0
    run_ticks(recorder, clock, ticks)
    assert {a.category for a in activity(recorder.store)[-ticks:]} == {kind}
    probe.idle = 0.0


@pytest.mark.parametrize("parts", [
    [("rest", TEN_MINUTES)], [("away", TEN_MINUTES)], [("rest", 60), ("away", 60)]])
def test_break_up_to_10_minutes_keeps_task(store, probe, clock, recorder, parts):
    """16-E"""
    key = _begin(store, probe, clock, recorder)
    for kind, ticks in parts:
        _break(probe, recorder, clock, kind, ticks)
    front(probe, *FRESH)
    assert tick(recorder, clock) == ("task", key)
    assert started(store) == key


@pytest.mark.parametrize("parts", [
    [("rest", TEN_MINUTES + 1)], [("away", TEN_MINUTES + 1)], [("rest", 60), ("away", 61)]])
def test_longer_break_ends_task(store, probe, clock, recorder, parts):
    """16-E, 16-I"""
    _begin(store, probe, clock, recorder)
    for kind, ticks in parts:
        _break(probe, recorder, clock, kind, ticks)
    front(probe, *FRESH)
    assert tick(recorder, clock) == ("study", None)
    assert started(store) is None


def test_other_todo_in_title_ends_task(store, probe, clock, recorder):
    """16-F"""
    _begin(store, probe, clock, recorder)
    other = add_todo(store, "가짜 실험 정리", "가짜과목B")
    front(probe, "winword.exe", "가짜 실험 정리 - Word")
    assert tick(recorder, clock) == ("task", other)
    assert started(store) is None
    front(probe, *WORD)
    assert tick(recorder, clock) == ("task", _linked_key(store, "report.docx"))


def _linked_key(store, name):
    (key,) = store.task_files()[name]
    return key


def test_short_name_without_course_does_not_switch(store, probe, clock, recorder):
    """16-F"""
    key = _begin(store, probe, clock, recorder)
    add_todo(store, "퀴즈", "가짜과목B")
    front(probe, "chrome.exe", "퀴즈 모음 - Chrome")
    assert tick(recorder, clock) == ("task", key)
    assert started(store) == key


def test_start_of_other_task_replaces(store, probe, clock, recorder):
    """16-G"""
    _begin(store, probe, clock, recorder)
    other = add_todo(store, "가짜 실험 정리")
    start(store, other, clock)
    assert tick(recorder, clock) == ("task", other)


@pytest.mark.parametrize("action", ["done", "delete"])
def test_done_or_deleted_ends_task(store, probe, clock, recorder, action):
    """16-G"""
    from deskmate import todos

    key = _begin(store, probe, clock, recorder)
    if action == "done":
        todos.set_done(store, key, True, clock.now())
    else:
        todos.delete(store, key)
    front(probe, *FRESH)
    assert tick(recorder, clock) == ("study", None)
    assert started(store) is None


@pytest.mark.parametrize("minutes, kept", [(9, True), (11, False)])
def test_pause(store, probe, clock, recorder, minutes, kept):
    """16-G"""
    from deskmate import control

    key = _begin(store, probe, clock, recorder)
    control.set_paused(store, True, clock.now())
    run_ticks(recorder, clock, minutes * 12)
    control.set_paused(store, False, clock.now())
    front(probe, *FRESH)
    assert tick(recorder, clock)[1] == (key if kept else None)


@pytest.mark.parametrize("minutes, kept", [(9, True), (11, False)])
def test_recorder_restart(cfg, store, probe, clock, recorder, minutes, kept):
    """16-G: 기록기를 다시 만들어도 10분 안이면 유지."""
    from deskmate.recorder import Recorder

    key = _begin(store, probe, clock, recorder)
    clock.advance(minutes * 60)
    front(probe, *FRESH)
    assert tick(Recorder(cfg, store, probe, clock), clock)[1] == (key if kept else None)


def test_front_files_are_linked(store, probe, clock, recorder):
    """16-H"""
    from stage3 import show, win

    key = add_todo(store)
    other = add_todo(store, "가짜 실험 정리")
    start(store, key, clock)
    behind = win("acrord32.exe", "behind.pdf - Reader")
    show(probe, win("winword.exe", "report.docx - Word"), behind)
    tick(recorder, clock)
    show(probe, win("chrome.exe", "Netflix rest.mp4 - Chrome"), behind)
    assert tick(recorder, clock)[0] == "rest"
    show(probe, win("winword.exe", "가짜 실험 정리.docx - Word"), behind)
    assert tick(recorder, clock) == ("task", other)

    assert store.task_files() == {"report.docx": {key}}
    front(probe, *WORD)
    assert started(store) is None
    assert tick(recorder, clock) == ("task", key)


def test_file_linked_to_two_tasks_is_not_used(store, probe, clock, recorder):
    """16-H"""
    key = _begin(store, probe, clock, recorder)
    other = add_todo(store, "가짜 실험 정리")
    start(store, other, clock)
    assert tick(recorder, clock) == ("task", other)
    assert store.task_files()["report.docx"] == {key, other}

    clock.advance(3600)  # 시작한 일이 끝난 뒤
    assert tick(recorder, clock) == ("study", None)
