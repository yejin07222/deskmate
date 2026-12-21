"""기록기 지연 빈틈은 자리 비움으로 채우지 않기 (PLAN.md ⑳). 가짜 시계와 가짜 박동만 쓴다.

약속: deskmate.heartbeat.Heartbeat(clock) 의 pulse(ts=None), longest_silence(start, end) -> 초,
SLEEP_SILENCE_SEC = 30. Recorder 의 heartbeat 속성 (기본 None).
"""
from datetime import timedelta

from conftest import T0, all_records, run_ticks

GAP = 90  # 초


def beats(recorder, clock, start, end, step=1):
    from deskmate.heartbeat import Heartbeat

    recorder.heartbeat = recorder.heartbeat or Heartbeat(clock)
    t = start
    while t <= end:
        recorder.heartbeat.pulse(t)
        t += timedelta(seconds=step)


def lag(recorder, clock, seconds=GAP):
    """한 틱 하고, seconds 뒤에 다음 틱. 사이에 박동은 계속 뛴다."""
    recorder.tick()
    last = clock.now()
    clock.advance(seconds)
    beats(recorder, clock, last, clock.now())
    recorder.tick()


def test_heartbeat_longest_silence(clock):
    from deskmate.heartbeat import Heartbeat

    beat = Heartbeat(clock)
    for sec in (0, 1, 2, 3, 40, 41):
        beat.pulse(T0 + timedelta(seconds=sec))
    assert beat.longest_silence(T0, T0 + timedelta(seconds=41)) == 37
    assert beat.longest_silence(T0 + timedelta(seconds=50), T0 + timedelta(seconds=80)) == 30
    assert beat.longest_silence(T0, T0 + timedelta(seconds=3)) == 1


def test_without_heartbeat_filled_as_sleep(recorder, store, clock):
    """1"""
    assert recorder.heartbeat is None
    recorder.tick()
    clock.advance(GAP)
    recorder.tick()
    assert {(r.presence, r.reason) for r in all_records(store)[1:-1]} == {("away", "sleep")}


def test_silent_heartbeat_is_sleep(recorder, store, clock):
    """1"""
    beats(recorder, clock, T0 - timedelta(seconds=10), T0)
    recorder.tick()
    clock.advance(GAP)
    recorder.tick()
    gap = all_records(store)[1:-1]
    assert gap and {(r.presence, r.reason) for r in gap} == {("away", "sleep")}


def test_lag_carries_same_window(recorder, store, probe, clock):
    """2"""
    probe.app, probe.title = "fakegame.exe", "가짜 게임"
    lag(recorder, clock)
    rows = all_records(store)
    assert len(rows) == GAP // 5 + 1
    assert all(r.reason != "sleep" for r in rows)
    assert {(r.app, r.title, r.presence) for r in rows} == {("fakegame.exe", "가짜 게임", "active")}
    assert [r.ts for r in rows] == [T0 + timedelta(seconds=5 * i) for i in range(len(rows))]


def test_lag_with_different_window_leaves_gap(recorder, store, probe, clock):
    """3"""
    probe.app, probe.title = "fakegame.exe", "가짜 게임"
    recorder.tick()
    last = clock.now()
    clock.advance(GAP)
    beats(recorder, clock, last, clock.now())
    probe.app, probe.title = "notepad.exe", "메모"
    recorder.tick()
    rows = all_records(store)
    assert len(rows) == 2
    assert not any(r.presence == "away" for r in rows)


def test_heartbeat_broken_midway_is_sleep(recorder, store, clock):
    """4"""
    recorder.tick()
    last = clock.now()
    clock.advance(GAP)
    beats(recorder, clock, last, last + timedelta(seconds=20))          # 20초 뛰고
    beats(recorder, clock, last + timedelta(seconds=80), clock.now())   # 60초 끊김
    recorder.tick()
    gap = all_records(store)[1:-1]
    assert gap and {(r.presence, r.reason) for r in gap} == {("away", "sleep")}


def test_lag_event_logged(recorder, store, clock):
    """5"""
    lag(recorder, clock)
    events = [e for e in store.events_between(T0 - timedelta(days=1), T0 + timedelta(days=1))
              if e.kind == "lag_gap"]
    assert len(events) == 1


def test_pause_inside_lag_not_filled(recorder, store, clock):
    """5"""
    recorder.tick()
    last = clock.now()
    clock.advance(GAP)
    beats(recorder, clock, last, clock.now())
    store.add_event(last + timedelta(seconds=10), "pause")
    store.add_event(last + timedelta(seconds=60), "resume")
    recorder.tick()
    assert len(all_records(store)) == 2


def test_away_continues(recorder, store, probe, clock):
    """6: 앞뒤가 모두 입력 없는 자리 비움이면 그 상태가 이어진다."""
    probe.idle = 3600.0
    lag(recorder, clock)
    rows = all_records(store)
    assert {r.presence for r in rows} == {"away"}
    assert all(r.reason != "sleep" for r in rows)
