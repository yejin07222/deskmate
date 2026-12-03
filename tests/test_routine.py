"""요구사항 47 — 반복 일 찾기."""
from datetime import timedelta

import pytest

from stage5 import at, config, rows, seed_activity

NOW = at(12)  # 2026-12-02 수


@pytest.fixture
def cfg(data_dir):
    return config(data_dir)


def use(store, day, hour=10, minute=0, minutes=12, **values):
    values = {"app": "fakeapp.exe", "title": "가짜 창", **values}
    seed_activity(store, at(hour, minute, day) + timedelta(minutes=minutes), minutes, **values)


def found(store, cfg, now=NOW):
    from deskmate import routine

    routine.update(store, cfg, now)
    return store_rows(cfg)


def store_rows(cfg):
    columns = ("kind", "value", "unit", "weekday", "minute")
    return rows(cfg.data_dir, "routines", ", ".join(columns))


# 47-A (day=-1 화, -2 월, -3 일, -4 토, -5 금, -7 수)
@pytest.mark.parametrize("days, unit, weekday", [
    ((-4, -3, -2), "daily", None),
    ((-5, -2, -1), "weekdays", None),
    ((-14, -7), "weekly", 2),
])
def test_units(store, cfg, days, unit, weekday):
    for day in days:
        use(store, day)
    assert found(store, cfg) == [("program", "fakeapp.exe", unit, weekday, 600)]


@pytest.mark.parametrize("uses", [
    [(-4, 0, 12), (-3, 0, 12)],                   # 2일 (요일이 다름)
    [(-7, 0, 12)],                                # 1번
    [(-14, 0, 12), (-7, 31, 12)],                 # 시각 차 31분
    [(-14, 0, 9), (-7, 0, 9)],                    # 10분 미만
    [(-35, 0, 12), (-7, 0, 12)],                  # 28일 밖
])
def test_not_enough(store, cfg, uses):
    for day, minute, minutes in uses:
        use(store, day, minute=minute, minutes=minutes)
    assert found(store, cfg) == []


def test_short_gaps_join(store, cfg):
    """끊김 10분 이하로 이어지며 합쳐 10분 이상이면 한 번."""
    for day in (-14, -7):
        use(store, day, minutes=6)
        use(store, day, minute=15, minutes=6)
    ((*_, minute),) = found(store, cfg)
    assert minute == 600


def test_across_midnight(store, cfg):
    """23:50 과 00:10 은 20분 차이."""
    use(store, -6, hour=23, minute=50)
    use(store, -4, hour=0, minute=10)   # 토
    use(store, -2, hour=23, minute=50)
    assert [r[:3] for r in found(store, cfg)] == [("program", "fakeapp.exe", "daily")]


@pytest.mark.parametrize("values, kind, value", [
    ({"category": "task", "todo_key": "my:1"}, "todo", "my:1"),
    ({"file": "notes.pdf", "title": "notes.pdf - Reader"}, "file", "notes.pdf"),
    ({"app": "whale.exe", "title": "가짜 영상 - 가짜사이트 - Whale"}, "site", "가짜사이트"),
])
def test_target_order(store, cfg, values, kind, value):
    for day in (-14, -7):
        use(store, day, **values)
    assert [r[:2] for r in found(store, cfg)] == [(kind, value)]


@pytest.mark.parametrize("values", [
    {"presence": "away", "category": "away"},
    {"presence": "excluded", "category": None, "app": "", "title": None},
    {"app": "explorer.exe", "title": "바탕 화면"},
])
def test_ignored_ticks(store, cfg, values):
    for day in (-14, -7):
        use(store, day, **values)
    assert found(store, cfg) == []


def test_excluded_word_not_candidate(store, data_dir):
    cfg = config(data_dir, exclude_words=("비밀일기",))
    for day in (-14, -7):
        use(store, day, file="비밀일기.pdf", title="비밀일기.pdf - Reader")
    assert all("비밀일기" not in r[1] for r in found(store, cfg))


def _two_weeks(store):
    for day in (-14, -7):
        use(store, day)


def test_no_duplicates_and_no_returns(store, cfg):
    """47-B"""
    from deskmate import routine

    _two_weeks(store)
    found(store, cfg)
    assert len(found(store, cfg)) == 1
    ((number,),) = rows(cfg.data_dir, "routines", "id")
    routine.answer(store, number, False, NOW)
    found(store, cfg)
    assert rows(cfg.data_dir, "routines", "id, answer") == [(number, 0)]


def test_stop_keeps_first_answer(store, cfg):
    from deskmate import routine

    _two_weeks(store)
    found(store, cfg)
    ((number,),) = rows(cfg.data_dir, "routines", "id")
    routine.answer(store, number, True, NOW)
    routine.stop(store, number, NOW + timedelta(days=1))
    found(store, cfg)
    assert rows(cfg.data_dir, "routines", "answer, active") == [(1, 0)]
