"""요구사항 32, 33, 35, 36, 38, 48 — 1분 확인, 기록, 제출 확인, 반응."""
import json
from datetime import timedelta

import pytest

from conftest import db_bytes, run_ticks
from lms_fakes import FakeCanvas, assignment, client, query, seed_assignment, seed_course
from stage3 import Desk, Opener, show, start
from stage5 import Alerts, at, config, rows, seed_activity, seed_routine, seed_suggestion


def judge_and_finish(coach, store, clock):
    """한 번 판단하고, 모아 둔 제안이 있으면 [끝내기]를 누른 틈을 만들어 건넨다."""
    from deskmate import timing
    from deskmate.store import to_text

    coach.tick()
    if timing.load(store):
        clock.advance(1)
        store.set_state("finished_ts", to_text(clock.now()))
        coach.tick()


class Case:
    def __init__(self, store, cfg, clock, **extra):
        self.store, self.cfg, self.clock = store, cfg, clock
        self.alerts, self.opener = Alerts(), Opener()
        self.extra = extra

    def coach(self, **extra):
        from deskmate.coach import Coach

        values = {"notify": self.alerts, "opener": self.opener, "list_windows": lambda: (),
                  "lms": None, "enabled": lambda: True, **self.extra, **extra}
        return Coach(self.store, self.cfg, self.clock, **values)

    def todo(self, title="가짜 보고서 작성", due="2026-12-10T23:59"):
        from deskmate import todos

        return todos.add(self.store, title, due=due)

    def level(self, value):
        from deskmate import coach

        coach.set_level(self.store, value)

    def check(self, coach=None, rest=1):
        """지금까지 쉬고 있었던 것으로 만들고 한 번 판단."""
        seed_activity(self.store, self.clock.now(), rest)
        judge_and_finish(coach or self.coach(), self.store, self.clock)

    def react(self, number, button):
        from deskmate import coach

        return coach.react(self.store, self.cfg, number, button, self.clock.now(), (),
                           self.opener)

    def suggestions(self, columns="kind, target, action, delivery, reaction"):
        return rows(self.cfg.data_dir, "suggestions", columns)


@pytest.fixture
def case(store, data_dir, clock):
    return Case(store, config(data_dir), clock)


def test_default_level_quiet(case):
    """49"""
    from deskmate import coach

    assert coach.level(case.store) == "quiet"
    with pytest.raises(ValueError):
        coach.set_level(case.store, "loud")
    assert coach.level(case.store) == "quiet"


def test_once_a_minute(case):
    """32"""
    coach = case.coach()
    for _ in range(60):  # 5분
        coach.tick()
        case.clock.advance(5)
    got = rows(case.cfg.data_dir, "decisions", "action")
    assert len(got) == 5
    assert {a for (a,) in got} <= {"none", "notify", "ask", "open"}


def test_no_decision_while_paused(case):
    """32"""
    from deskmate import control

    control.set_paused(case.store, True, case.clock.now())
    case.coach().tick()
    assert rows(case.cfg.data_dir, "decisions") == []


def test_records_every_decision(case):
    """38"""
    case.check()  # 조용히: 안 함
    case.clock.advance(60)
    case.level("normal")
    case.todo()
    case.check()

    first, waited, second = rows(case.cfg.data_dir, "decisions",
                                 "observed, action, reason, suggestion_id")
    assert (first[1], first[3]) == ("none", None) and first[2]
    assert (waited[1], waited[3]) == ("wait", None) and waited[2]
    assert second[1] == "ask" and second[2] and second[3] is not None
    assert json.loads(first[0]) and json.loads(second[0])
    ((number, kind, message, delivery),) = case.suggestions("id, kind, message, delivery")
    assert (number, kind, delivery) == (second[3], "next", "sent")
    assert case.alerts.sent == [message]
    assert message == "지금 가짜 보고서 작성 할까요?"


def test_no_titles_or_excluded_words_in_records(store, data_dir, clock):
    """38"""
    case = Case(store, config(data_dir, exclude_words=("비밀일기",)), clock)
    case.level("normal")
    case.todo("비밀일기 정리")
    seed_activity(case.store, clock.now(), 1, title="창제목-XYZZY - Whale")
    case.coach().tick()

    text = str(rows(data_dir, "decisions")) + str(rows(data_dir, "suggestions"))
    assert rows(data_dir, "decisions")
    assert "XYZZY" not in text and "비밀일기" not in text


@pytest.mark.parametrize("how", ["error", "disabled"])
def test_delivery_failure_recorded(case, how):
    case.level("normal")
    case.todo()
    if how == "error":
        case.alerts.failing = True
    coach = case.coach(enabled=lambda: how != "disabled")
    case.check(coach)
    case.clock.advance(16 * 60)
    coach.tick()

    ((delivery, reaction),) = case.suggestions("delivery, reaction")[:1]
    assert delivery != "sent" and reaction is None


def test_ignore_after_15_minutes(case):
    """33, 35"""
    case.level("normal")
    case.todo()
    coach = case.coach()
    case.check(coach)
    case.clock.advance(14 * 60)
    coach.tick()
    assert case.suggestions("reaction")[0] == (None,)
    case.clock.advance(2 * 60)
    coach.tick()
    assert case.suggestions("reaction")[0] == ("ignore",)
    assert case.react(1, "start") is False and case.opener.opened == []


def test_same_todo_twice_a_day(case):
    """52-C"""
    case.level("normal")
    case.todo()
    coach = case.coach()
    for _ in range(5):  # 61분 간격
        case.check(coach)
        case.clock.advance(61 * 60)
    assert len(case.alerts.sent) == 2
    case.clock.current = at(10, day=1)
    case.check(coach)
    assert len(case.alerts.sent) == 3


def _strict_rest(case):
    """긴 휴식 알림 하나. 마감 없는 할 일이라 위험과 할 일 제안은 없다."""
    case.level("strict")
    case.todo(due=None)
    coach = case.coach()
    case.check(coach, rest=17)
    ((number, kind),) = case.suggestions("id, kind")
    assert kind == "rest"
    return coach, number


def _after(case, coach, minutes):
    """minutes 분 뒤까지 계속 쉬었을 때 보낸 알림 수."""
    seed_activity(case.store, case.clock.now() + timedelta(minutes=minutes), minutes)
    case.clock.advance(minutes * 60)
    judge_and_finish(coach, case.store, case.clock)
    return len(case.alerts.sent)


def test_later_asks_again_after_30_minutes(case):
    """33"""
    coach, number = _strict_rest(case)
    assert case.react(number, "later") is True
    assert _after(case, coach, 29) == 1
    assert _after(case, coach, 2) == 2
    assert case.suggestions("reaction")[0] == ("later",)


def test_rest_button_quiets_an_hour(case):
    """33"""
    coach, number = _strict_rest(case)
    case.react(number, "rest")
    assert _after(case, coach, 59) == 1
    assert _after(case, coach, 2) == 2
    assert case.suggestions("reaction")[0] == ("refuse",)


def test_stop_button_quiets_until_midnight(case):
    """33"""
    coach, number = _strict_rest(case)
    case.react(number, "stop")
    assert _after(case, coach, 5 * 60) == 1
    case.clock.current = at(10, day=1)
    case.check(coach, rest=17)
    assert len(case.alerts.sent) == 2
    assert case.suggestions("reaction")[0] == ("refuse",)


def test_study_button_corrects_break(case):
    """33"""
    coach, number = _strict_rest(case)
    began = case.clock.now() - timedelta(minutes=17)
    case.react(number, "study")
    got = case.store.activity_between(began, case.clock.now())
    assert got and {a.category for a in got} == {"study"}
    assert _after(case, coach, 59) == 1
    assert case.suggestions("reaction")[0] == ("correct",)


def test_answered_or_unknown_refused(case):
    coach, number = _strict_rest(case)
    assert case.react(number + 100, "rest") is False
    assert case.react(number, "rest") is True
    assert case.react(number, "stop") is False
    assert case.suggestions("reaction") == [("refuse",)]


# 36
def _lms_case(store, data_dir, clock, **remote):
    fake = FakeCanvas()
    fake.assignments[1] = [assignment(11, **remote)]
    case = Case(store, config(data_dir), clock, lms=client(fake))
    seed_course(data_dir)
    seed_assignment(data_dir, 11)
    case.level("normal")
    return case, fake


def test_lms_checked_before_sending(store, data_dir, clock):
    case, fake = _lms_case(store, data_dir, clock)
    case.check()
    assert len(case.alerts.sent) == 1 and fake.requests
    assert all(r.get_method() == "GET" and r.data is None for r in fake.requests)


def test_submitted_on_lms_not_sent(store, data_dir, clock):
    case, _ = _lms_case(store, data_dir, clock, state="submitted",
                        submitted_at="2026-12-02T00:00:00Z")
    case.check()
    assert case.alerts.sent == [] and case.opener.opened == []
    assert query(data_dir, "SELECT submitted FROM assignments") == [(1,)]


@pytest.mark.parametrize("how", ["server", "no_client"])
def test_check_failure_not_sent(store, data_dir, clock, how):
    case, fake = _lms_case(store, data_dir, clock)
    fake.failing = {1}
    case.check(case.coach(lms=None) if how == "no_client" else None)
    assert case.alerts.sent == []
    ((action, reason),) = rows(data_dir, "decisions", "action, reason")
    assert action == "none" and reason


def test_recent_check_reused(store, data_dir, clock):
    """10분 안에 확인했으면 다시 읽지 않고 보낸다."""
    case, fake = _lms_case(store, data_dir, clock)
    coach = case.coach()
    case.check(coach)
    count = len(fake.requests)
    query(data_dir, "DELETE FROM suggestions")  # 다시 보낼 수 있게
    clock.advance(5 * 60)
    case.check(coach)
    assert len(case.alerts.sent) == 2 and len(fake.requests) == count


@pytest.mark.parametrize("values", [{"submitted": 1}, {"excused": 1},
                                    {"excused": 1, "online": 0}])
@pytest.mark.parametrize("level", ["quiet", "normal", "strict"])
def test_submitted_or_excused_never(store, data_dir, clock, level, values):
    case = Case(store, config(data_dir), clock, lms=client(FakeCanvas()))
    seed_course(data_dir)
    seed_assignment(data_dir, 11, due_at="2026-12-02T11:00:00+09:00", **values)
    case.level(level)
    case.check(rest=30)
    assert case.alerts.sent == [] and case.opener.opened == []


# 48
def test_routine_once_a_day(case):
    seed_routine(case.cfg.data_dir, answer=1)
    coach = case.coach()
    case.check(coach)
    case.react(1, "rest")
    case.clock.advance(5 * 60)
    case.check(coach)
    assert case.suggestions("kind, target, action") == [("routine", "routine:1", "ask")]


def test_unconfirmed_routine_silent(case):
    seed_routine(case.cfg.data_dir)
    case.check()
    assert case.alerts.sent == []


# 바로 열기의 반응
@pytest.mark.parametrize("used, expected", [(True, "accept"), (False, "ignore")])
def test_opened_directly(tmp_path, store, data_dir, probe, clock, used, expected):
    case = Case(store, config(data_dir), clock)
    desk = Desk(tmp_path / "desk")
    key = case.todo()
    start(store, key, clock)
    show(probe, desk.report)
    recorder = desk.recorder(case.cfg, store, probe, clock)
    run_ticks(recorder, clock, 24)
    clock.advance(3600)
    for number in (101, 102):
        seed_suggestion(data_dir, number, at(10, day=number - 104), reaction="accept",
                        target=key)
    case.level("strict")
    coach = case.coach()
    case.check(coach)
    assert case.opener.opened == [desk.paths["report.docx"]]
    assert case.suggestions("action, reaction")[-1] == ("open", None)

    show(probe, desk.report if used else desk.blank)
    run_ticks(recorder, clock, 24)
    clock.advance(15 * 60)
    coach.tick()
    assert case.suggestions("reaction")[2] == (expected,)


def test_db_has_no_token(store, data_dir, clock):
    from lms_fakes import TOKEN

    case, _ = _lms_case(store, data_dir, clock)
    case.check()
    assert TOKEN.encode() not in db_bytes(data_dir)
