"""요구사항 5, 8 — 손공부 모드, 일시정지·재개."""
from conftest import all_records, run_ticks


def _audio_count(store):
    return sum(len(r.audio) for r in all_records(store))


def test_hand_study_until_turned_off(recorder, store, probe, clock):
    from deskmate.control import is_hand_study, set_hand_study

    probe.app, probe.title = "explorer.exe", "바탕 화면"
    probe.idle = 600.0

    set_hand_study(store, True)
    assert is_hand_study(store)
    run_ticks(recorder, clock, 3)

    set_hand_study(store, False)
    assert not is_hand_study(store)
    run_ticks(recorder, clock, 1)

    rows = all_records(store)
    assert [(r.presence, r.reason) for r in rows[:3]] == [("reading", "hand_study")] * 3
    assert rows[3].presence == "away"


def test_pause_and_resume(recorder, store, probe, clock):
    from deskmate.control import is_paused, set_paused
    from deskmate.models import AudioSource

    probe.audio = (AudioSource("spotify.exe", "가수 - 곡"),)
    run_ticks(recorder, clock, 2)

    set_paused(store, True, clock.now())
    assert is_paused(store)
    run_ticks(recorder, clock, 3)
    assert len(all_records(store)) == 2
    assert _audio_count(store) == 2

    clock.advance(600)  # 오래 멈춰 있어도 절전 공백으로 채우면 안 된다
    set_paused(store, False, clock.now())
    assert not is_paused(store)
    run_ticks(recorder, clock, 2)

    rows = all_records(store)
    assert len(rows) == 4
    assert _audio_count(store) == 4
    assert all(r.presence == "active" for r in rows)
