"""요구사항 1, 2, 3 — 기록기 틱."""
from datetime import timedelta

from conftest import T0, all_records, run_ticks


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
