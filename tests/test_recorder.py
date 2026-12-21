"""요구사항 1, 2, 3 — 기록기 틱."""
from datetime import timedelta

import pytest

from conftest import T0, all_records, make_config, run_ticks


def test_tick_every_interval(recorder, store, probe, clock):
    """1: 60초(12틱) → 정확히 12행, 5초 간격, 그 순간의 앞 창."""
    windows = [(f"app{i}.exe", f"창 {i}") for i in range(12)]
    for app, title in windows:
        probe.app, probe.title = app, title
        recorder.tick()
        clock.advance(5)

    rows = all_records(store)
    assert len(rows) == 12
    assert [r.ts for r in rows] == [T0 + timedelta(seconds=5 * i) for i in range(12)]
    assert [(r.app, r.title) for r in rows] == windows


def test_default_interval_is_5_seconds(cfg):
    assert cfg.interval_sec == 5


def test_audio_saved_with_tick(recorder, store, probe, clock):
    """2: 앞 창이 메모장이어도 소리 행이 남고, 소리가 없으면 0개."""
    from deskmate.models import AudioSource

    probe.audio = (AudioSource("chrome.exe", None), AudioSource("spotify.exe", "가수 - 곡"))
    run_ticks(recorder, clock, 1)
    probe.audio = ()
    run_ticks(recorder, clock, 1)

    first, second = all_records(store)
    assert first.app == "notepad.exe"
    assert {(a.app, a.title) for a in first.audio} == {
        ("chrome.exe", None), ("spotify.exe", "가수 - 곡")}
    assert len(second.audio) == 0


def test_sleep_gap_filled(recorder, store, clock):
    """3-⑤: 틱 사이 10분 공백 → 빠진 120칸이 away/sleep, 소리 없음."""
    recorder.tick()
    clock.advance(605)  # 직전 틱과 지금 사이에 빠진 틱이 120개
    recorder.tick()

    rows = all_records(store)
    assert len(rows) == 122
    gap = rows[1:-1]
    assert [r.ts for r in gap] == [T0 + timedelta(seconds=5 * i) for i in range(1, 121)]
    assert {(r.presence, r.reason) for r in gap} == {("away", "sleep")}
    assert all(len(r.audio) == 0 for r in gap)


# 요구사항 46 — 기록 제외 단어. 가짜 단어만 쓴다.
WORDS = ("SecretApp", "비밀일기")


def _word_recorder(data_dir, store, probe, clock):
    from deskmate.recorder import Recorder

    return Recorder(make_config(data_dir, exclude_words=WORDS), store, probe, clock)


def _assert_excluded(row):
    assert (row.app, row.title, row.presence, row.reason) == ("", None, "excluded", "excluded")
    assert row.audio == ()


@pytest.mark.parametrize("app, title", [
    ("chrome.exe", "SecretApp - Chrome"),
    ("notepad.exe", "내비밀일기장"),
    ("secretapp.exe", "깨끗한 제목"),
])
def test_excluded_word_leaves_only_time(data_dir, store, probe, clock, app, title):
    """46-D: 시각만 있는 1행. 깨끗한 소리 항목도 저장하지 않는다."""
    from deskmate.models import AudioSource

    probe.app, probe.title = app, title
    probe.audio = (AudioSource("spotify.exe", "가수 - 곡"),)
    _word_recorder(data_dir, store, probe, clock).tick()

    rows = all_records(store)
    assert len(rows) == 1
    assert rows[0].ts == T0
    _assert_excluded(rows[0])


def test_excluded_ticks_are_not_a_gap(data_dir, store, probe, clock):
    """46-D: 제외가 이어져도 틱마다 1행이고 절전으로 채우지 않는다."""
    recorder = _word_recorder(data_dir, store, probe, clock)
    recorder.tick()
    clock.advance(5)
    probe.title = "SecretApp - Chrome"
    run_ticks(recorder, clock, 6)
    probe.title = "메모 - 메모장"
    run_ticks(recorder, clock, 1)

    rows = all_records(store)
    assert [r.ts for r in rows] == [T0 + timedelta(seconds=5 * i) for i in range(8)]
    assert [r.reason == "excluded" for r in rows] == [False] + [True] * 6 + [False]
    assert (rows[-1].app, rows[-1].title) == ("notepad.exe", "메모 - 메모장")


@pytest.mark.parametrize("audio_app, audio_title", [
    ("secretapp.exe", None),
    ("spotify.exe", "비밀일기를 쓰자"),
    ("chrome.exe", "secretapp - chrome"),
])
def test_excluded_word_in_audio(data_dir, store, probe, clock, audio_app, audio_title):
    """46-E: 앞 창은 깨끗해도 소리 내는 프로그램이 걸리면 틱 전체를 제외."""
    from deskmate.models import AudioSource

    probe.audio = (AudioSource("player.exe", "깨끗한 곡"),
                   AudioSource(audio_app, audio_title))
    _word_recorder(data_dir, store, probe, clock).tick()

    rows = all_records(store)
    assert len(rows) == 1
    _assert_excluded(rows[0])


@pytest.mark.parametrize("idle, locked, hand_study", [
    (600.0, False, False),
    (0.0, True, False),
    (600.0, False, True),
])
def test_excluded_word_wins_over_presence(data_dir, store, probe, clock,
                                          idle, locked, hand_study):
    """46-G: 입력 없음, 잠금, 공부 모드에서도 걸리면 제외."""
    from deskmate import control

    probe.title = "SecretApp - 강의.pdf"
    probe.idle, probe.locked = idle, locked
    control.set_hand_study(store, hand_study)
    _word_recorder(data_dir, store, probe, clock).tick()

    rows = all_records(store)
    assert len(rows) == 1
    _assert_excluded(rows[0])


# 3단계 — 16-B
def test_activity_saved_for_every_tick(recorder, store, probe, clock):
    run_ticks(recorder, clock, 3)
    probe.idle = 600.0
    run_ticks(recorder, clock, 2)

    rows = store.activity_between(T0, clock.now())
    assert [r.ts for r in rows] == [r.ts for r in all_records(store)]
    assert [r.category for r in rows] == ["study"] * 3 + ["away"] * 2
    assert [r.rule for r in rows] == [10] * 3 + [2] * 2


def test_excluded_tick_is_not_classified(data_dir, store, probe, clock):
    recorder = _word_recorder(data_dir, store, probe, clock)
    probe.title = "SecretApp"
    recorder.tick()
    assert all(r.category is None for r in store.activity_between(T0, T0))


# 5단계 — 32, 47-B
def test_routines_computed_at_start_and_date_change(cfg, store, probe, clock, monkeypatch):
    from conftest import wait_until
    from deskmate import routine
    from deskmate.recorder import Recorder

    calls = []
    monkeypatch.setattr(routine, "update", lambda store, cfg, now: calls.append(now.date()))
    recorder = Recorder(cfg, store, probe, clock)
    run_ticks(recorder, clock, 3)
    assert wait_until(lambda: len(calls) == 1)
    clock.advance(24 * 3600)
    run_ticks(recorder, clock, 3)
    assert wait_until(lambda: len(calls) == 2)
    assert calls[0] != calls[1]


def test_recorder_drives_coach(cfg, store, probe, clock):
    from conftest import wait_until
    from deskmate.recorder import Recorder

    class FakeCoach:
        ticks = 0

        def tick(self):
            self.ticks += 1

    coach = FakeCoach()
    run_ticks(Recorder(cfg, store, probe, clock, coach=coach), clock, 3)
    assert wait_until(lambda: coach.ticks >= 1)
