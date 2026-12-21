"""요구사항 20 — 과제별 작업 환경.

environment.build(store, key) -> .items: {(종류, 값)}
"""
import pytest

from conftest import run_ticks
from stage3 import Desk, add_todo, audio, show, start


def _items(store, key):
    from deskmate import environment

    return set(environment.build(store, key).items)


def test_front_files_and_sounding_programs(tmp_path, cfg, store, probe, clock):
    """20-A: 20% 는 들어가고 15% 는 빠진다."""
    desk = Desk(tmp_path / "desk")
    recorder = desk.recorder(cfg, store, probe, clock)
    key = add_todo(store)
    other = add_todo(store, "가짜 실험 정리")
    game = desk.blank

    start(store, key, clock)
    show(probe, desk.report, desk.notes, desk.music, game)
    for i in range(20):
        probe.audio = audio(*(["spotify.exe"] if i < 4 else []),
                            *(["explorer.exe"] if i < 3 else []))
        run_ticks(recorder, clock, 1)
    probe.audio = ()
    start(store, other, clock)
    show(probe, desk.other, desk.report)
    run_ticks(recorder, clock, 2)

    assert _items(store, key) == {("file", "report.docx"), ("program", "spotify.exe")}
    assert _items(store, other) == {("file", "other.docx")}


def test_file_seen_once_in_front_is_included(tmp_path, cfg, store, probe, clock):
    """20-E"""
    desk = Desk(tmp_path / "desk")
    recorder = desk.recorder(cfg, store, probe, clock)
    key = add_todo(store)
    start(store, key, clock)
    show(probe, desk.report, desk.other)
    run_ticks(recorder, clock, 10)
    show(probe, desk.notes, desk.report, desk.other)
    run_ticks(recorder, clock, 1)

    assert _items(store, key) == {("file", "report.docx"), ("file", "notes.pdf")}


# 6단계 — LLM, 앞뒤로 정한 틱의 파일은 작업 환경에 넣지 않는다
@pytest.mark.parametrize("how", ["llm", "neighbor"])
def test_guessed_files_not_included(tmp_path, cfg, store, probe, clock, how):
    from stage6 import FakeSDK, choice, give_clue, make_judge

    desk = Desk(tmp_path / "desk")
    key = add_todo(store)
    give_clue(store, clock, "other.docx - Word")
    sdk = FakeSDK(choice("T1")) if how == "llm" else None
    recorder = desk.recorder(cfg, store, probe, clock, judge=make_judge(store, cfg, clock, sdk))
    named = desk.window("winword.exe", "report.docx - Word")
    work = type(named)(named.app, named.exe_path, "가짜 보고서 작성 - Word")
    if how == "neighbor":
        show(probe, work)
        run_ticks(recorder, clock, 6)
    show(probe, desk.other)
    run_ticks(recorder, clock, 66 if how == "llm" else 24)
    if how == "neighbor":
        show(probe, work)
        run_ticks(recorder, clock, 6)

    assert any(a.todo_key == key and a.file == "other.docx"
               for a in store.activity_between(clock.now().replace(hour=0), clock.now()))
    assert ("file", "other.docx") not in _items(store, key)
    assert "other.docx" not in store.task_files()
