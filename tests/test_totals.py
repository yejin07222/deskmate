"""요구사항 54 — 누적 시간 (PLAN.md 9단계). T0 는 2026-12-02(수) 10:00."""
import re
from datetime import timedelta

from conftest import T0
from stage3 import Opener, add_todo, start

MONDAY = T0.replace(day=30, month=11, hour=0)


def seed(store, begin, minutes, key, category="task"):
    from deskmate.models import Activity

    store.add_activities([Activity(begin + timedelta(seconds=5 * n), category,
                                   key if category == "task" else None, 3)
                          for n in range(minutes * 12)])


def page(cfg, store, clock):
    from deskmate import web

    app = web.App(store, cfg, clock, Opener(), lambda: ())
    return app.handle("GET", "/", {"Host": f"127.0.0.1:{cfg.web_port}"}, b"")[2].decode()


def history(store):
    """A: 오늘 1시간 40분, 이번 주 8시간, 총 18시간. B: 12분(지난주)."""
    a, b = add_todo(store, "가짜 시험 준비"), add_todo(store, "가짜 실험 정리")
    seed(store, T0 - timedelta(hours=3), 100, a)
    seed(store, MONDAY, 380, a)  # 월요일 0시 틱부터 이번 주
    seed(store, MONDAY - timedelta(hours=11), 600, a)  # 일요일까지는 지난주
    seed(store, MONDAY - timedelta(days=3), 12, b)
    seed(store, T0 - timedelta(hours=1), 10, a, "rest")
    seed(store, T0 - timedelta(minutes=30), 10, a, "away")
    return a, b


def now_line(text):
    box = re.search(r'<section id="top".*?</section>', text, re.S)[0]
    return " · ".join(t.strip() for t in re.findall(r">([^<]+)<", box) if t.strip())


def rows(text):
    return {name: next(r for r in re.findall(r'<li class="todo.*?</li>', text, re.S) if name in r)
            for name in ("가짜 시험 준비", "가짜 실험 정리")}


def test_now_line(cfg, store, clock):
    """5, 6"""
    a, _ = history(store)
    start(store, a, clock)
    clock.advance(12 * 60)
    expected = "가짜 시험 준비 · 00:12:00 · 오늘 1시간 40분 · 이번 주 8시간 · 총 18시간"
    assert expected in now_line(page(cfg, store, clock))

    start(store, a, clock)
    assert expected.replace("00:12:00", "00:00:00") in now_line(page(cfg, store, clock))


def test_survives_reopen(cfg, data_dir, clock):
    """6"""
    from deskmate.store import Store

    first = Store.open(data_dir)
    a, _ = history(first)
    first.close()
    again = Store.open(data_dir)
    try:
        start(again, a, clock)
        assert "총 18시간" in now_line(page(cfg, again, clock))
    finally:
        again.close()


def test_rows(cfg, store, clock):
    """7"""
    history(store)
    got = rows(page(cfg, store, clock))
    assert "<small>이번 주 8시간 · 총 18시간</small>" in got["가짜 시험 준비"]
    assert "<small>이번 주 0분 · 총 12분</small>" in got["가짜 실험 정리"]


def test_no_record(cfg, store, clock):
    """7"""
    key = add_todo(store)
    assert "<small>" not in page(cfg, store, clock)
    start(store, key, clock)
    assert "00:00:00 · 오늘 0분 · 이번 주 0분 · 총 0분" in now_line(page(cfg, store, clock))
