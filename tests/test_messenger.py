"""메신저는 "시작"한 일로 치지 않기 (PLAN.md ⑲). 가짜 창과 가짜 설정만 쓴다."""
import pytest

from conftest import run_ticks
from stage3 import activity, add_todo, front, start, started, tick
from stage5 import config
from test_auto_start import FIVE, NAMED, work
from test_session import FRESH, WORD, _begin

DISCORD = ("discord.exe", "가짜 서버 - Discord")
KAKAO = ("KakaoTalk.exe", "가짜 친구")
TEN_MINUTES = 120
SHORT = 12  # 1분 틱 수


def _make(data_dir, store, probe, clock, **settings):
    from deskmate.recorder import Recorder

    return Recorder(config(data_dir, **settings), store, probe, clock)


def test_defaults_and_example():
    from pathlib import Path

    from deskmate.config import Config

    assert tuple(p.lower() for p in Config().messenger_programs) == ("discord.exe", "kakaotalk.exe")
    text = (Path(__file__).parent.parent / "config.example.toml").read_text(encoding="utf-8")
    assert "messenger_programs" in text


@pytest.mark.parametrize("window", [DISCORD, KAKAO])
def test_messenger_not_started_task(store, probe, clock, recorder, window):
    key = _begin(store, probe, clock, recorder)
    front(probe, *window)
    assert tick(recorder, clock) == ("rest", None)
    assert activity(store)[-1].rule == 8
    front(probe, *FRESH)
    assert tick(recorder, clock) == ("task", key)
    assert started(store) == key


def test_other_program_still_started_task(store, probe, clock, recorder):
    key = _begin(store, probe, clock, recorder)
    front(probe, "slackapp.exe", "가짜 화면")
    assert tick(recorder, clock) == ("task", key)
    assert activity(store)[-1].rule == 5


def test_messenger_title_with_todo_name(store, probe, clock, recorder):
    key = _begin(store, probe, clock, recorder)
    front(probe, "discord.exe", "가짜 보고서 작성 - Discord")
    assert tick(recorder, clock) == ("task", key)
    assert activity(store)[-1].rule == 3


def test_setting_changes_list(data_dir, store, probe, clock):
    rec = _make(data_dir, store, probe, clock, messenger_programs=("slackapp.exe",))
    key = _begin(store, probe, clock, rec)
    front(probe, "slackapp.exe", "가짜 화면")
    assert tick(rec, clock) == ("rest", None)
    front(probe, *DISCORD)
    assert tick(rec, clock) == ("task", key)


def test_up_to_ten_minutes_keeps_task(store, probe, clock, recorder):
    key = _begin(store, probe, clock, recorder)
    front(probe, *DISCORD)
    run_ticks(recorder, clock, TEN_MINUTES)
    front(probe, *FRESH)
    assert tick(recorder, clock) == ("task", key)
    assert started(store) == key


def test_longer_than_ten_minutes_ends_task(store, probe, clock, recorder):
    _begin(store, probe, clock, recorder)
    front(probe, *DISCORD)
    run_ticks(recorder, clock, TEN_MINUTES + 1)
    front(probe, *FRESH)
    assert tick(recorder, clock) == ("study", None)
    assert started(store) is None


def test_work_between_resets_break(store, probe, clock, recorder):
    key = _begin(store, probe, clock, recorder)
    for _ in range(3):
        front(probe, *DISCORD)
        run_ticks(recorder, clock, TEN_MINUTES - 10)
        front(probe, *WORD)
        run_ticks(recorder, clock, 2)
    assert started(store) == key


def test_brief_messenger_keeps_auto_count(store, probe, clock, recorder):
    key = add_todo(store)
    began = clock.now()
    work(probe, recorder, clock, ticks=40)
    work(probe, recorder, clock, DISCORD, ticks=SHORT)
    work(probe, recorder, clock, ticks=FIVE - 40)
    assert started(store) is None
    work(probe, recorder, clock, ticks=1)
    assert started(store) == key
    assert store.get_state("session_since") == began.isoformat()


def test_long_messenger_restarts_auto_count(store, probe, clock, recorder):
    add_todo(store)
    work(probe, recorder, clock, ticks=40)
    work(probe, recorder, clock, DISCORD, ticks=SHORT + 1)
    work(probe, recorder, clock, ticks=FIVE)
    assert started(store) is None
