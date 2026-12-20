"""말 거는 타이밍 (PLAN.md ⑯). 가짜 데이터만. 실제 알림은 없다.

약속: state "finished_ts", Coach.flush(moment) 는 데모용.
"""
from datetime import timedelta

import pytest

from conftest import T0
from stage5 import config, rows, seed_activity
from test_coach import Case

TICK = timedelta(seconds=5)


class Plain(Case):
    def check(self, coach=None, rest=1):
        """틈을 만들지 않고 한 번 판단만 한다."""
        seed_activity(self.store, self.clock.now(), rest)
        (coach or self.coach()).tick()


@pytest.fixture
def case(store, data_dir, clock):
    return Plain(store, config(data_dir), clock)


def held(case, level="normal"):
    """할 일 제안을 골라 둔 상태."""
    case.level(level)
    case.todo()
    coach = case.coach()
    case.check(coach, rest=17)
    return coach


def live(case, coach, seconds, category="rest", presence="active", reason="input",
         app="whale.exe"):
    """seconds 초 동안 5초마다 기록하고 coach.tick."""
    from deskmate.models import Activity, Record

    for _ in range(seconds // 5):
        case.clock.advance(5)
        ts = case.clock.now()
        case.store.insert_records([Record(ts, app, "가짜 화면", presence, reason)])
        case.store.add_activities([Activity(ts, category, None, 8)])
        coach.tick()


def reasons(case):
    return [r[0] for r in rows(case.cfg.data_dir, "decisions", "reason")]


def test_not_at_once(case):
    """1"""
    coach = held(case)
    assert case.alerts.sent == [] and case.suggestions() == []
    live(case, coach, 300)
    assert case.alerts.sent == []
    assert any(r.startswith("틈을 기다림") for r in reasons(case))


def test_back_from_away(case):
    """1"""
    coach = held(case)
    live(case, coach, 60, "away", "away", "idle_away", "")
    assert case.alerts.sent == []
    live(case, coach, 5)
    assert len(case.alerts.sent) == 1
    ((ts,),) = case.suggestions("ts")
    assert ts == case.clock.now().isoformat()  # 15분은 여기서부터
    assert any(r.startswith("기다렸다가 자리에서 돌아왔을 때 보냄") for r in reasons(case))


def test_left_rest(case):
    """1"""
    coach = held(case)
    live(case, coach, 20, "study", app="hwp.exe")
    assert case.alerts.sent == []  # 30초가 안 됨
    live(case, coach, 20, "study", app="hwp.exe")
    assert len(case.alerts.sent) == 1
    assert any("휴식에서 넘어갔을 때" in r for r in reasons(case))


def test_window_opened(case):
    """1"""
    coach = held(case)
    live(case, coach, 5, None, reason="own", app="")
    assert len(case.alerts.sent) == 1
    assert any("DeskMate 창을 열었을 때" in r for r in reasons(case))


def test_after_finish(case, store):
    """1"""
    coach = held(case)
    live(case, coach, 10)
    store.set_state("finished_ts", (case.clock.now() + TICK).isoformat())
    live(case, coach, 5)
    assert len(case.alerts.sent) == 1
    assert any("끝내기를 눌렀을 때" in r for r in reasons(case))


def test_after_thirty_minutes(case):
    """1"""
    coach = held(case)
    live(case, coach, 29 * 60)
    assert case.alerts.sent == []
    live(case, coach, 2 * 60)
    assert len(case.alerts.sent) == 1 and len(case.suggestions()) == 1
    assert any(r.startswith("30분을 기다려 보냄") for r in reasons(case))


def test_strict_at_once(case):
    """2"""
    held(case, "strict")
    assert len(case.alerts.sent) == 1


@pytest.mark.parametrize("level", ["quiet", "normal"])
def test_risk_at_once(case, level):
    """2"""
    case.level(level)
    case.todo(due="2026-12-02T10:30")
    case.check()
    assert len(case.alerts.sent) == 1
    assert case.suggestions("kind") == [("risk",)]


@pytest.mark.parametrize("change, why", [("started", "하는 일"), ("done", "끝난"),
                                         ("paused", "일시정지")])
def test_dropped(case, store, change, why):
    """3"""
    from deskmate import control, session, todos

    coach = held(case)
    key = todos.list_todos(store, now=case.clock.now())[0].key
    if change == "started":
        session.start(store, key, case.clock.now())
    elif change == "done":
        todos.set_done(store, key, True, case.clock.now())
    else:
        control.set_paused(store, True, case.clock.now())
    store.set_state("finished_ts", (case.clock.now() + TICK).isoformat())
    live(case, coach, 5)
    assert case.alerts.sent == [] and case.suggestions() == []
    assert any(r.startswith("기다리다 보내지 않음") and why in r for r in reasons(case))


def test_review_not_repeated(case):
    """3"""
    asked = []

    class Model:
        def ask(self, purpose, payload, schema):
            asked.append(purpose)
            return {"send": True, "reason": "가짜", "message": "{todo} 할까요?"}

    case.extra = {"llm": Model()}
    coach = held(case)
    live(case, coach, 600)
    assert asked == ["review"]


def test_reviewed_sentence_kept(case, store):
    """3"""
    class Model:
        def ask(self, purpose, payload, schema):
            return {"send": True, "reason": "가짜", "message": "{todo} 해볼까요?"}

    case.extra = {"llm": Model()}
    coach = held(case)
    store.set_state("finished_ts", (case.clock.now() + TICK).isoformat())
    live(case, coach, 5)
    assert case.alerts.sent == ["가짜 보고서 작성 해볼까요?"]
