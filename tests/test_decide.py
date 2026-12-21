"""요구사항 34, 35, 36, 37, 48, 49, 52 — 순수 판단."""
from datetime import timedelta

import pytest

from stage5 import at, config, routine_row, todo

NOW = at(10)
LEVELS = ("quiet", "normal", "strict")
EVENING = ("19:00-23:00",)


@pytest.fixture
def cfg(data_dir):
    return config(data_dir)


def choose(cfg, **values):
    from deskmate import decide

    base = {"now": NOW, "cfg": cfg, "level": "normal", "todos": (), "spent": {},
            "category": "rest", "presence": "active", "hand_study": False, "rest_sec": 0,
            "started_at": None, "excluded": False, "paused": False, "quiet_until": None,
            "past": (), "routines": (), "doing": frozenset(), "resume": None}
    return decide.choose(decide.Context(**{**base, **values}))


def past(kind="next", ago=timedelta(hours=2), target="my:1", reaction="ignore",
         action="ask", delivery="sent", now=NOW, when=None):
    from deskmate import decide

    ts = when or now - ago
    return decide.Past(ts=ts, kind=kind, situation=decide.situation(kind, ts, target),
                       target=target, action=action, reaction=reaction,
                       reaction_ts=ts if reaction else None, delivery=delivery)


def history(kind, *reactions, hour=10, target="my:99", **values):
    """지난 날들의 반응. 앞의 것이 오래된 것."""
    return tuple(past(kind, target=target, reaction=r,
                      when=at(hour, day=i - len(reactions)), **values)
                 for i, r in enumerate(reactions))


def risky(**values):
    return todo(due=at(11), **values)


# 34-위험
@pytest.mark.parametrize("due, spent, classes, expected", [
    (at(20), 0, (), True),                      # 남은 1시간 < 2시간
    (at(22), 0, (), False),                     # 남은 3시간
    (at(19, 40), 90 * 60, (), False),           # 필요 30분, 남은 40분
    (at(19, 20), 90 * 60, (), True),
    (at(19, 20), 5 * 3600, (), True),           # 최소 30분
    (at(22), 0, ("수 19:00-21:00",), True),     # 수업 시간 제외
    (at(22), 0, ("목 19:00-21:00",), False),
    (at(9), 0, (), False),                      # 마감 지남
    (None, 0, (), False),
])
def test_at_risk(data_dir, due, spent, classes, expected):
    from deskmate import decide

    cfg = config(data_dir, work_hours=EVENING, class_times=classes)
    assert decide.at_risk(todo(due=due), spent, NOW, cfg) is expected


@pytest.mark.parametrize("level", LEVELS)
def test_risk_notifies_at_every_level(cfg, level):
    """34"""
    got = choose(cfg, level=level, todos=(risky(),))
    assert (got.action, got.kind, got.target) == ("notify", "risk", "my:1")
    assert got.reason


@pytest.mark.parametrize("values", [
    {"done": True}, {"submitted": True}, {"kind": "event"}, {"due": at(9)}, {"due": None}])
@pytest.mark.parametrize("level", LEVELS)
def test_nothing_for_finished_or_unusable(cfg, level, values):
    """36, 52-A"""
    got = choose(cfg, level=level, todos=(todo(**{"due": at(11), **values}),))
    assert got.action == "none"


# 34 — 긴 휴식
def planned(case):
    """결정 3의 세 경우. (설정 값, Context 값)"""
    if case == "work_hours":  # 마감 없는 할 일: 위험과 할 일 제안은 나오지 않는다
        return {}, {"todos": (todo(due=None),)}
    if case == "routine":
        return ({"work_hours": ()},
                {"routines": (routine_row(minute=9 * 60 + 40, duration_min=60),),
                 "past": (past("routine", ago=timedelta(minutes=20), target="routine:1"),)})
    return {"work_hours": ()}, {"started_at": NOW - timedelta(minutes=50)}


CASES = ("work_hours", "routine", "started")


@pytest.mark.parametrize("case", CASES)
def test_long_rest_strict_only(data_dir, case):
    settings, values = planned(case)
    cfg = config(data_dir, **settings)
    got = choose(cfg, level="strict", rest_sec=16 * 60, **values)
    assert (got.action, got.kind) == ("notify", "rest")
    assert choose(cfg, level="strict", rest_sec=15 * 60, **values).action == "none"
    for level in ("quiet", "normal"):
        assert choose(cfg, level=level, rest_sec=3 * 3600, **values).action == "none"


@pytest.mark.parametrize("values", [{}, {"started_at": NOW - timedelta(minutes=61)}])
def test_long_rest_outside_planned_time(data_dir, values):
    cfg = config(data_dir, work_hours=())
    got = choose(cfg, level="strict", rest_sec=3600, todos=(todo(due=None),), **values)
    assert got.action == "none"


# 52
@pytest.mark.parametrize("level, expected", [
    ("quiet", "none"), ("normal", "ask"), ("strict", "ask")])
def test_next_by_level(cfg, level, expected):
    """52-A, 52-B: 마감이 가장 가까운 할 일."""
    items = (todo("my:2", due=at(23, day=9)), todo("my:1", due=at(23, day=3)))
    got = choose(cfg, level=level, todos=items)
    assert got.action == expected
    if expected != "none":
        assert (got.kind, got.target) == ("next", "my:1")


@pytest.mark.parametrize("reactions, expected", [
    (("accept", "accept"), "open"), (("accept", "ignore"), "ask"), (("accept",), "ask")])
def test_next_opens_after_two_accepts(cfg, reactions, expected):
    """52-B"""
    got = choose(cfg, level="strict", todos=(todo(),), past=history("next", *reactions))
    assert got.action == expected
    normal = choose(cfg, level="normal", todos=(todo(),), past=history("next", *reactions))
    assert normal.action == "ask"


@pytest.mark.parametrize("values", [
    {"category": "task"}, {"category": "study"}, {"hand_study": True}])
def test_next_not_while_working(cfg, values):
    """52-A"""
    assert choose(cfg, todos=(todo(),), **values).action == "none"


@pytest.mark.parametrize("settings", [
    {"work_hours": EVENING}, {"class_times": ("수 09:30-11:00",)}])
def test_next_only_in_free_work_hours(data_dir, settings):
    """52-A"""
    assert choose(config(data_dir, **settings), todos=(todo(),)).action == "none"


@pytest.mark.parametrize("agos, action, expected", [
    ((timedelta(minutes=59),), "ask", "none"),
    ((timedelta(minutes=61),), "ask", "ask"),
    ((timedelta(minutes=150), timedelta(minutes=70)), "ask", "none"),
    ((timedelta(minutes=150), timedelta(minutes=70)), "open", "none"),
    ((timedelta(hours=20), timedelta(hours=19)), "ask", "ask"),  # 어제
])
def test_next_twice_a_day(cfg, agos, action, expected):
    """52-C"""
    sent = tuple(past(ago=a, action=action) for a in agos)
    assert choose(cfg, todos=(todo(),), past=sent).action == expected


def test_priority(data_dir):
    """52-D: 위험 > 반복 일 > 할 일 제안 > 긴 휴식."""
    cfg = config(data_dir)
    base = {"level": "strict", "rest_sec": 3600}
    near, routine = risky(), routine_row(minute=600)
    assert choose(cfg, todos=(near,), routines=(routine,), **base).kind == "risk"
    assert choose(cfg, todos=(todo(),), routines=(routine,), **base).kind == "routine"
    assert choose(cfg, todos=(todo(),), **base).kind == "next"
    assert choose(cfg, todos=(todo(due=None),), **base).kind == "rest"


# 37 — 보내지 않는 때
def everything(**values):
    return {"level": "strict", "todos": (risky(),), "routines": (routine_row(),),
            "rest_sec": 3600, **values}


@pytest.mark.parametrize("values", [
    {"presence": "away", "category": "away"}, {"category": "task"}, {"category": "study"},
    {"hand_study": True}, {"quiet_until": NOW + timedelta(minutes=1)}, {"excluded": True},
    {"paused": True}])
def test_blocked(cfg, values):
    assert choose(cfg, **everything(**values)).action == "none"


def test_blocked_in_class(data_dir):
    cfg = config(data_dir, class_times=("수 09:30-11:00",))
    assert choose(cfg, **everything()).action == "none"


def test_quiet_time_over(cfg):
    got = choose(cfg, **everything(quiet_until=NOW - timedelta(minutes=1)))
    assert got.action != "none"


@pytest.mark.parametrize("level, limit", [("quiet", 1), ("normal", 3), ("strict", 6)])
@pytest.mark.parametrize("action", ["ask", "open"])
def test_hourly_limit(cfg, level, limit, action):
    """37: 최근 60분. 바로 열기도 센다."""
    def sent(count, ago):
        return tuple(past("routine", target=f"routine:{50 + i}", action=action,
                          ago=timedelta(minutes=ago)) for i in range(count))

    values = {"level": level, "todos": (risky(),)}
    assert choose(cfg, past=sent(limit, 59), **values).action == "none"
    assert choose(cfg, past=sent(limit - 1, 59), **values).action == "notify"
    assert choose(cfg, past=sent(limit, 61), **values).action == "notify"


def test_hourly_limit_from_settings(data_dir):
    cfg = config(data_dir, alerts_per_hour_quiet=2)
    one = (past("routine", target="routine:9", ago=timedelta(minutes=5)),)
    assert choose(cfg, level="quiet", todos=(risky(),), past=one).action == "notify"


def test_pending_suggestion_not_repeated(cfg):
    waiting = (past(ago=timedelta(minutes=5), reaction=None),)
    assert choose(cfg, todos=(todo(),), past=waiting).action == "none"


# 35
@pytest.fixture
def far_work(data_dir):
    # 오늘은 작업 시간대가 없어 마감이 가까우면 항상 위험
    return config(data_dir, work_hours=())


@pytest.mark.parametrize("reactions, hours, expected", [
    ((), 2.5, "none"), ((), 3.5, "notify"),
    (("ignore",) * 3, 5.5, "none"), (("ignore",) * 3, 6.5, "notify"),
    (("accept",) * 3, 1.5, "none"), (("accept",) * 3, 2.5, "notify"),
])
def test_risk_interval_follows_reactions(far_work, reactions, hours, expected):
    # 직전 알림(간격 확인용)은 조정에 세지 않게 반응 없이 둔다.
    sent = (past("risk", ago=timedelta(hours=hours), reaction=None),)
    got = choose(far_work, todos=(todo(due=at(15)),), past=history("risk", *reactions) + sent)
    assert got.action == expected


def adjusted_interval(cfg, older):
    """직전 위험 알림 4시간 뒤: 기본과 더 → 알림, 덜 → 없음. 2.5시간 뒤: 더 → 알림."""
    def at_hours(hours):
        sent = (past("risk", ago=timedelta(hours=hours), reaction=None),)
        return choose(cfg, todos=(todo(due=at(15)),), past=older + sent).action

    if at_hours(4) == "none":
        return "less"
    return "more" if at_hours(2.5) == "notify" else "base"


def h(kind, *reactions, **values):
    return (kind, reactions, values)


@pytest.mark.parametrize("older, expected", [
    # 같은 시간대 3개 이상이면 그것만
    ([h("risk", *("accept",) * 5, hour=20), h("risk", *("ignore",) * 3)], "less"),
    # 2개 이하면 같은 종류 전체의 최근 5개
    ([h("risk", *("accept",) * 5, hour=20), h("risk", "ignore", "ignore")], "more"),
    ([h("risk", "ignore", "ignore", "ignore", hour=20)], "less"),
    # 전체도 2개 이하면 기본값
    ([h("risk", "ignore", "ignore")], "base"),
    # 다른 종류는 섞이지 않는다
    ([h("next", *("ignore",) * 5)], "base"),
    # later 와 전달 실패는 세지 않는다
    ([h("risk", "ignore", "ignore", "later")], "base"),
    ([h("risk", "ignore", "ignore"), h("risk", "ignore", delivery="failed")], "base"),
])
def test_adjustment_fallback(far_work, older, expected):
    made = ()
    for kind, reactions, values in older:  # 뒤에 적은 것이 같은 시간대의 지난 반응
        made += history(kind, *reactions, **values)
    assert adjusted_interval(far_work, made) == expected


def test_next_less_once_a_day(cfg):
    ignored = history("next", "ignore", "ignore", "ignore")
    one = (past(ago=timedelta(minutes=90)),)
    assert choose(cfg, todos=(todo(),), past=one).action == "ask"
    assert choose(cfg, todos=(todo(),), past=ignored + one).action == "none"
    assert choose(cfg, todos=(todo(),), past=ignored).action == "ask"  # 끄지는 않는다


@pytest.mark.parametrize("reaction, minutes", [("ignore", 30), ("accept", 10)])
def test_rest_threshold_follows_reactions(data_dir, reaction, minutes):
    cfg = config(data_dir, work_hours=())
    values = {"level": "strict", "past": history("rest", *(reaction,) * 3),
              "started_at": NOW - timedelta(minutes=45)}
    assert choose(cfg, rest_sec=minutes * 60, **values).action == "none"
    assert choose(cfg, rest_sec=minutes * 60 + 60, **values).kind == "rest"


def test_adjustment_keeps_limits(far_work):
    accepted = history("risk", *("accept",) * 5)
    one = (past("routine", target="routine:9", ago=timedelta(minutes=5)),)
    values = {"level": "quiet", "todos": (todo(due=at(15)),)}
    assert choose(far_work, past=accepted + one, **values).action == "none"
    assert choose(far_work, past=accepted, category="task", **values).action == "none"


# 48, 49 — 반복 일
@pytest.mark.parametrize("level", LEVELS)
def test_routine_asks(data_dir, level):
    cfg = config(data_dir, work_hours=())
    got = choose(cfg, level=level, routines=(routine_row(),))
    assert (got.action, got.kind, got.target) == ("ask", "routine", "routine:1")


@pytest.mark.parametrize("row, now, expected", [
    ({}, at(10, 14), "ask"),
    ({}, at(9, 59), "none"),
    ({}, at(10, 16), "none"),
    ({"answer": None}, NOW, "none"),
    ({"answer": 0}, NOW, "none"),
    ({"active": 0}, NOW, "none"),
    ({"unit": "weekly", "weekday": 2}, NOW, "ask"),
    ({"unit": "weekly", "weekday": 3}, NOW, "none"),
    ({"unit": "weekdays"}, NOW, "ask"),
    ({"unit": "weekdays"}, at(10, day=3), "none"),  # 토요일
])
def test_routine_time(data_dir, row, now, expected):
    cfg = config(data_dir, work_hours=())
    assert choose(cfg, now=now, routines=(routine_row(**row),)).action == expected


def test_routine_once_a_day_and_not_while_doing(data_dir):
    cfg = config(data_dir, work_hours=())
    sent = (past("routine", target="routine:1", ago=timedelta(minutes=5)),)
    assert choose(cfg, now=at(10, 6), routines=(routine_row(),), past=sent).action == "none"
    doing = frozenset({("program", "fakeapp.exe")})
    assert choose(cfg, routines=(routine_row(),), doing=doing).action == "none"


@pytest.mark.parametrize("days, expected", [((-5, -3, -1), "none"), ((-6, -4, -2), "ask")])
def test_routine_every_other_time_when_ignored(data_dir, days, expected):
    """35"""
    cfg = config(data_dir, work_hours=())
    sent = tuple(past("routine", target="routine:1", when=at(10, day=d)) for d in days)
    assert choose(cfg, routines=(routine_row(),), past=sent).action == expected


@pytest.mark.parametrize("level, expected", [("normal", "ask"), ("strict", "open")])
def test_routine_opens_after_two_accepts(data_dir, level, expected):
    cfg = config(data_dir, work_hours=())
    sent = history("routine", "accept", "accept", target="routine:1")
    assert choose(cfg, level=level, routines=(routine_row(),), past=sent).action == expected


# 51
@pytest.mark.parametrize("level, expected", [
    ("quiet", "ask"), ("normal", "ask"), ("strict", "open")])
def test_resume_by_level(cfg, level, expected):
    """돌아온 순간은 작업 중이어도 보낸다."""
    got = choose(cfg, level=level, todos=(todo(),), category="task", resume=("my:1", 360))
    assert (got.action, got.kind, got.target) == (expected, "resume", "my:1")


def test_resume_needs_longer_break_when_ignored(cfg):
    ignored = history("resume", *("ignore",) * 3)
    values = {"todos": (todo(),), "category": "task", "past": ignored}
    assert choose(cfg, resume=("my:1", 9 * 60), **values).action == "none"
    assert choose(cfg, resume=("my:1", 10 * 60), **values).action == "ask"


@pytest.mark.parametrize("block", ["quiet_time", "hourly_limit"])
def test_resume_respects_quiet_and_limit(cfg, block):
    if block == "quiet_time":
        values = {"quiet_until": NOW + timedelta(minutes=1)}
    else:
        values = {"past": (past("routine", target="routine:9", ago=timedelta(minutes=5)),)}
    got = choose(cfg, level="quiet", todos=(todo(),), category="task",
                 resume=("my:1", 360), **values)
    assert got.action == "none"


# 33 — "30분 뒤에"는 재알림 간격보다 우선한다
def later(kind="next", sent=40, pressed=31, target="my:1", now=NOW, action="ask"):
    """sent 분 전에 보냈고 pressed 분 전에 "30분 뒤에"를 눌렀다."""
    from dataclasses import replace

    entry = past(kind, target=target, reaction="later", action=action,
                 ago=timedelta(minutes=sent), now=now)
    return replace(entry, reaction_ts=now - timedelta(minutes=pressed))


@pytest.mark.parametrize("pressed, expected", [(29, "none"), (31, "ask")])
def test_later_overrides_next_gap(cfg, pressed, expected):
    got = choose(cfg, todos=(todo(),), past=(later(pressed=pressed),))
    assert got.action == expected


@pytest.mark.parametrize("pressed, expected", [(29, "none"), (31, "notify")])
def test_later_overrides_risk_interval(far_work, pressed, expected):
    sent = (later("risk", pressed=pressed, action="notify"),)
    assert choose(far_work, todos=(todo(due=at(15)),), past=sent).action == expected


@pytest.mark.parametrize("pressed, expected", [(29, "none"), (31, "ask")])
def test_later_overrides_routine_window(data_dir, pressed, expected):
    cfg = config(data_dir, work_hours=())
    now = at(10, 35)  # 반복 일 시각 10:00 의 15분 밖, 오늘 이미 한 번 물음
    sent = (later("routine", sent=34, pressed=pressed, target="routine:1", now=now),)
    got = choose(cfg, now=now, routines=(routine_row(),), past=sent)
    assert got.action == expected


def test_later_sends_only_once(far_work):
    """다시 보낸 뒤에는 보통 간격을 따른다."""
    sent = (later("risk", sent=50, pressed=45, action="notify"),
            past("risk", ago=timedelta(minutes=14), action="notify"))
    assert choose(far_work, todos=(todo(due=at(15)),), past=sent).action == "none"


def test_later_keeps_daily_count(cfg):
    sent = (past(ago=timedelta(minutes=150)), later())
    assert choose(cfg, todos=(todo(),), past=sent).action == "none"


def test_later_keeps_hourly_limit(far_work):
    # 조용히는 한 시간에 1번: 40분 전에 보낸 것이 이미 찼다.
    sent = (later("risk", action="notify"),)
    values = {"level": "quiet", "todos": (todo(due=at(15)),)}
    assert choose(far_work, past=sent, **values).action == "none"
    sent = (later("risk", sent=65, pressed=55, action="notify"),)
    assert choose(far_work, past=sent, **values).action == "notify"
