"""19 — 개입 검토는 막기만 한다. 마감 위험은 막을 수 없다."""
import pytest

from lms_fakes import BASE, FakeCanvas, assignment, client, seed_assignment, seed_course
from stage3 import Opener
from test_coach import judge_and_finish
from stage5 import Alerts, at, config, rows, seed_activity, seed_suggestion
from stage6 import KEY, FakeSDK, make_llm, schema_of, verdict

TITLE = "가짜 보고서 작성"
NEXT_DEFAULT = f"지금 {TITLE} 할까요?"
RISK_DEFAULT = f"{TITLE} 마감이 가까워요. 지금 시작할까요?"
FAR, SOON = "2026-12-10T23:59", "2026-12-02T11:00"


class Case:
    def __init__(self, store, clock, data_dir, answer=None, level="normal", key=KEY,
                 stop_reason="end_turn", opener=None, lms=None, **settings):
        from deskmate import coach

        self.store, self.clock, self.data_dir = store, clock, data_dir
        self.cfg = config(data_dir, **settings)
        self.sdk = FakeSDK(verdict() if answer is None else answer, stop_reason)
        self.alerts, self.opener = Alerts(), opener or Opener()
        self.coach = coach.Coach(
            store, self.cfg, clock, notify=self.alerts, opener=self.opener, lms=lms,
            llm=make_llm(store, self.cfg, clock, self.sdk, key=key))
        coach.set_level(store, level)

    def todo(self, due=FAR):
        from deskmate import todos

        return todos.add(self.store, TITLE, due=due)

    def check(self):
        seed_activity(self.store, self.clock.now(), 1, title="창제목-XYZZY - Whale")
        judge_and_finish(self.coach, self.store, self.clock)

    def delivered(self):
        return [r for r in self.store.suggestions() if r["delivery"] == "sent"
                and r["reaction"] is None]

    def reviews(self):
        return rows(self.data_dir, "reviews", "kind, target, rule_action, llm_send, reason")


@pytest.fixture
def make(store, clock, data_dir):
    def build(**kwargs):
        return Case(store, clock, data_dir, **kwargs)

    return build


def test_rule_none_no_call(make):
    case = make(level="quiet")
    case.todo()
    case.check()
    assert case.sdk.requests == [] and case.alerts.sent == []


def test_allowed(make):
    case = make()
    key = case.todo()
    case.check()
    assert case.alerts.sent == [f"{TITLE} 지금 해볼까요?"]
    assert case.reviews() == [("next", key, "ask", 1, "가짜 이유")]
    ((number,),) = rows(case.data_dir, "reviews", "suggestion_id")
    assert number == case.delivered()[0]["id"]
    assert "창제목-XYZZY" not in case.sdk.sent and key not in case.sdk.sent


def test_blocked_holds_60_minutes(make, clock):
    case = make(answer=verdict(send=False))
    key = case.todo()
    case.check()
    assert case.alerts.sent == [] and case.delivered() == []
    assert case.reviews() == [("next", key, "ask", 0, "가짜 이유")]
    for _ in range(59):
        clock.advance(60)
        case.check()
    assert len(case.sdk.requests) == 1
    clock.advance(120)
    case.check()
    assert len(case.sdk.requests) == 2


def test_blocked_not_counted_in_hourly_limit(make, clock):
    case = make(answer=verdict(send=False), alerts_per_hour_normal=1)
    case.todo()
    case.check()
    from deskmate import todos

    todos.add(case.store, "가짜 급한 일", due=SOON)
    clock.advance(60)
    case.check()
    assert len(case.alerts.sent) == 1 and "가짜 급한 일" in case.alerts.sent[0]


@pytest.mark.parametrize("send", [False, True])
def test_blocks_direct_open(make, store, data_dir, send):
    seed_course(data_dir)
    seed_assignment(data_dir, 11, name=TITLE)
    canvas = FakeCanvas()
    canvas.assignments = {1: [assignment(11, name=TITLE)]}
    for number in (1, 2):
        seed_suggestion(data_dir, number, at(9, number, day=-1), target="lms:11",
                        reaction="accept")
    case = make(answer=verdict(send=send), level="strict", lms=client(canvas),
                lms_url=BASE)  # 같은 호스트의 주소만 연다
    case.check()
    assert bool(case.opener.opened) is send
    assert bool(case.alerts.sent) is send
    assert case.reviews()[0][2] == "open"


def test_later_reminder_not_reviewed(make, data_dir):
    case = make(answer=verdict(send=False))
    key = case.todo()
    seed_suggestion(data_dir, 7, at(9, 25), target=key, reaction="later")
    case.check()
    assert len(case.alerts.sent) == 1
    assert [r for r in case.reviews() if r[3] == 0] == []


@pytest.mark.parametrize("settings", [
    {"answer": verdict(send=False)},
    {"answer": RuntimeError("x")},
    {"answer": ConnectionRefusedError()},
    {"answer": TimeoutError()},
    {"key": None, "llm_provider": "anthropic"},
    {"llm_daily_limit": 1, "answer": verdict(send=False), "used": True},
    {"stop_reason": "refusal"},
])
def test_risk_always_sent(make, clock, settings):
    used = settings.pop("used", False)
    case = make(**settings)
    if used:
        case.coach.llm.ask("classify", {}, {"type": "object"})
    key = case.todo(SOON)
    case.check()
    assert case.alerts.sent == [RISK_DEFAULT]
    assert [(r["kind"], r["target"]) for r in case.delivered()] == [("risk", key)]
    assert all(r[3] is None for r in case.reviews())


def test_risk_message_only(make):
    case = make(answer={"message": "{todo} 마감 전에 볼까요?"})
    case.todo(SOON)
    case.check()
    assert case.alerts.sent == [f"{TITLE} 마감 전에 볼까요?"]
    schema = schema_of(case.sdk.requests[0])
    assert set(schema["properties"]) == {"message"}
    assert [(r[0], r[3]) for r in case.reviews()] == [("risk", None)]


@pytest.mark.parametrize("message, used", [
    ("{todo} 해볼까요?", True),
    ("{todo} " + "가" * 60, False),
    ("{todo}\n해볼까요?", False),
    ("이제 해볼까요?", False),
])
def test_message(make, message, used):
    case = make(answer=verdict(message=message))
    case.todo()
    case.check()
    expected = message.replace("{todo}", TITLE) if used else NEXT_DEFAULT
    assert case.alerts.sent == [expected]


@pytest.mark.parametrize("settings", [
    {"answer": RuntimeError("x")}, {"answer": ConnectionRefusedError()},
    {"answer": TimeoutError()}, {"key": None, "llm_provider": "anthropic"},
    {"stop_reason": "refusal"}, {"answer": "그냥 글"}])
def test_failure_keeps_rule_decision(make, settings):
    case = make(**settings)
    case.todo()
    case.check()
    assert case.alerts.sent == [NEXT_DEFAULT]


# 검토를 기다리는 사이에 "보내지 않는 때"가 되면 보내지 않는다.
CHANGES = ("paused", "task", "study", "hand_study", "away", "excluded", "class", "quiet",
           "limit")


def _during_review(make, store, clock, data_dir, due, change):
    """LLM 이 답하기까지 60초가 걸리고, 그사이에 change 가 생긴다."""
    from deskmate import control
    from deskmate.store import to_text

    settings = {"alerts_per_hour_normal": 1} if change == "limit" else {}
    if change == "class":
        settings["class_times"] = ("수 10:01-12:00",)
    case = make(**settings)

    def answer(text, schema):
        clock.advance(60)
        category = change if change in ("task", "study", "away") else "rest"
        presence = {"away": "away", "excluded": "excluded"}.get(change, "active")
        seed_activity(store, clock.now(), 1, presence=presence,
                      category=None if change == "excluded" else category)
        if change == "paused":
            control.set_paused(store, True, clock.now())
        elif change == "hand_study":
            control.set_hand_study(store, True)
        elif change == "quiet":
            store.set_state("quiet_until", to_text(clock.now().replace(hour=23)))
        elif change == "limit":
            seed_suggestion(data_dir, 90, clock.now(), kind="routine", target="routine:9",
                            reaction="accept")
        if "send" in schema["properties"]:
            return verdict()
        return {"message": "{todo} 마감 전에 볼까요?"}

    case.sdk.answer = answer
    case.todo(due)
    case.check()
    assert len(case.sdk.requests) == 1
    return case


@pytest.mark.parametrize("due", [FAR, SOON])
@pytest.mark.parametrize("change", CHANGES)
def test_rechecked_before_sending(make, store, clock, data_dir, due, change):
    case = _during_review(make, store, clock, data_dir, due, change)

    assert case.alerts.sent == []
    assert [r for r in case.store.suggestions() if r["kind"] in ("next", "risk")] == []
    action, reason = rows(data_dir, "decisions", "action, reason")[-1]
    assert action == "none" and reason


@pytest.mark.parametrize("due", [FAR, SOON])
def test_sent_when_nothing_changed(make, store, clock, data_dir, due):
    case = _during_review(make, store, clock, data_dir, due, None)
    assert len(case.alerts.sent) == 1


def test_not_sent_after_review_not_counted_as_sent(make, store, clock, data_dir):
    """LLM 결정은 남기되, 보내지 않았으므로 "보낸 것"의 결과에 세지 않는다."""
    from deskmate.intervention_metrics import review_outcomes

    _during_review(make, store, clock, data_dir, FAR, "task")
    assert rows(data_dir, "reviews", "llm_send, suggestion_id") == [(1, None)]
    got = review_outcomes(store)
    assert (got["sent"], got["blocked"]) == (0, 0)


def test_ask_back_not_rechecked_with_moving_clock(store, data_dir, probe, clock):
    """실제 시계는 늘 흐른다. LLM 을 부르지 않은 되묻기("공부" 추측)는 그대로 보낸다."""
    from deskmate import coach

    from stage3 import add_todo, front
    from stage6 import LECTURE, APP, make_recorder

    class Moving:
        def now(self):
            clock.advance(0.001)
            return clock.now()

    add_todo(store)
    cfg = config(data_dir)
    recorder = make_recorder(cfg, store, probe, clock)
    alerts = Alerts()
    teller = coach.Coach(store, cfg, Moving(), notify=alerts, opener=Opener(),
                         judge=recorder.judge,
                         llm=make_llm(store, cfg, clock, FakeSDK()))
    front(probe, APP, LECTURE)
    for _ in range(36):
        recorder.tick()
        teller.tick()
        clock.advance(5)
    assert alerts.sent == ["공부 중인가요?"]
