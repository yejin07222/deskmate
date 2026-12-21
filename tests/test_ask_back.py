"""18-질문, 18-답 — 되묻기."""
import pytest

from stage3 import Opener, add_todo
from stage5 import Alerts, config, rows
from stage6 import APP, LECTURE, VAGUE, choice, FakeSDK, give_clue, make_recorder, results
from stage3 import front


class Case:
    def __init__(self, store, probe, clock, data_dir, sdk=None, **settings):
        from deskmate import coach

        settings.setdefault("alerts_per_hour_normal", 50)
        self.store, self.probe, self.clock = store, probe, clock
        self.cfg = config(data_dir, **settings)
        self.alerts = Alerts()
        self.recorder = make_recorder(self.cfg, store, probe, clock, sdk)
        self.coach = coach.Coach(store, self.cfg, clock, notify=self.alerts, opener=Opener(),
                                 judge=self.recorder.judge)
        coach.set_level(store, "normal")

    def watch(self, title, seconds, app=APP):
        front(self.probe, app, title)
        for _ in range(seconds // 5):
            self.recorder.tick()
            self.coach.tick()
            self.clock.advance(5)

    def asked(self):
        return [r for r in self.store.suggestions() if r["kind"] == "classify"]

    def react(self, number, button, picked=None):
        from deskmate import coach

        return coach.react(self.store, self.cfg, number, button, self.clock.now(), (),
                           Opener(), choice=picked)


@pytest.fixture
def make(store, probe, clock, data_dir):
    def build(**kwargs):
        return Case(store, probe, clock, data_dir, **kwargs)

    build.store = store
    build.clock = clock
    return build


@pytest.mark.parametrize("title, message", [
    (VAGUE, "쉬는 중인가요?"), (LECTURE, "공부 중인가요?")])
def test_asks_once_after_two_minutes(make, title, message):
    """추측 "공부" 중에도 보낸다."""
    add_todo(make.store)  # 규칙 7 은 후보 할 일이 있어야 애매하다
    case = make()
    case.watch(title, 110)
    assert case.asked() == []
    case.watch(title, 120)
    ((row),) = case.asked()
    assert row["message"] == message and row["delivery"] == "sent"
    assert case.alerts.sent == [message]
    case.watch(title, 1200)  # 무응답이어도 같은 제목은 한 번
    assert len(case.asked()) == 1


def test_no_ask_when_title_no_longer_front(make):
    case = make()
    case.watch(VAGUE, 60)
    case.watch("가짜 다른 화면", 60)
    assert case.asked() == []


def test_no_ask_when_llm_knows(make):
    add_todo(make.store)
    give_clue(make.store, make.clock, VAGUE)
    case = make(sdk=FakeSDK(choice("rest")))
    case.watch(VAGUE, 600)
    assert case.asked() == []


def test_asks_when_llm_unsure(make):
    case = make(sdk=FakeSDK(choice("unknown")))
    case.watch(VAGUE, 480)
    assert len(case.asked()) == 1


@pytest.mark.parametrize("limit, expected", [(None, 5), (2, 2)])
def test_daily_limit(make, limit, expected):
    case = make(**({} if limit is None else {"ask_daily_limit": limit}))
    for number in range(7):
        case.watch(f"가짜 화면 {number}번", 180)
        for row in case.asked():
            case.react(row["id"], "no")
    assert len(case.asked()) == expected


def test_hourly_limit_shared(make):
    case = make(alerts_per_hour_normal=1)
    case.watch(VAGUE, 180)
    case.react(case.asked()[0]["id"], "no")
    case.watch("가짜 다른 화면", 600)
    assert len(case.asked()) == 1


def test_waits_for_pending_answer(make):
    case = make()
    case.watch(VAGUE, 180)
    case.watch("가짜 다른 화면", 300)
    assert len(case.asked()) == 1


@pytest.mark.parametrize("blocked", ["paused", "away", "class", "quiet", "hand_study",
                                     "certain"])
def test_not_asked(make, store, probe, clock, blocked):
    from deskmate import control
    from deskmate.store import to_text

    case = make(**({"class_times": ("수 09:00-12:00",)} if blocked == "class" else {}))
    title = VAGUE
    if blocked == "paused":
        control.set_paused(store, True, clock.now())
    elif blocked == "away":
        probe.idle = 7200
    elif blocked == "quiet":
        store.set_state("quiet_until", to_text(clock.now().replace(hour=23)))
    elif blocked == "hand_study":
        control.set_hand_study(store, True)
    elif blocked == "certain":
        add_todo(store)
        title = "가짜 보고서 작성 - Word"
    case.watch(title, 600)
    # 확실한 경우는 1분 뒤 자동으로 시작하고 그것만 알린다 (PLAN.md ⑪-1)
    assert case.asked() == []
    assert case.alerts.sent == (["가짜 보고서 작성 켰음 [취소]"] if blocked == "certain" else [])


@pytest.mark.parametrize("title, button, picked, reaction, category", [
    (VAGUE, "yes", None, "accept", "rest"),
    (LECTURE, "yes", None, "accept", "study"),
    (VAGUE, "no", None, "refuse", "rest"),
    (LECTURE, "no", None, "refuse", "study"),
    (VAGUE, "other", "study", "correct", "study"),
    (LECTURE, "other", "rest", "correct", "rest"),
    (VAGUE, "other", "todo", "correct", "task"),
])
def test_answers(make, store, clock, title, button, picked, reaction, category):
    """답은 구간과 다음 분류에 반영하고, 다시 묻거나 보내지 않는다."""
    key = add_todo(store)
    sdk = FakeSDK(choice("unknown"))
    case = make(sdk=sdk)
    case.watch(title, 480)
    (row,) = case.asked()
    calls = len(sdk.requests)
    assert case.react(row["id"], button, key if picked == "todo" else picked)
    assert not case.react(row["id"], button, picked)  # 이미 답함

    todo = key if category == "task" else None
    case.watch(title, 480)
    assert case.asked()[0]["reaction"] == reaction and len(case.asked()) == 1
    assert results(store, clock, title) == {(category, todo)}
    assert len(sdk.requests) == calls


@pytest.mark.parametrize("button, picked", [
    ("other", "my:999"), ("other", None), ("other", "party"), ("format", None)])
def test_bad_answer_refused(make, button, picked):
    case = make()
    case.watch(VAGUE, 180)
    (row,) = case.asked()
    assert not case.react(row["id"], button, picked)
    assert case.asked()[0]["reaction"] is None


def test_ignored_and_expired(make):
    case = make()
    case.watch(VAGUE, 180)
    (row,) = case.asked()
    case.watch("가짜 다른 화면", 960)
    assert case.asked()[0]["reaction"] == "ignore"
    assert not case.react(row["id"], "yes")


def test_study_button_remembers_titles(make, store, clock, data_dir):
    """5단계 "이건 공부 중이야"도 그 구간 제목들에 "공부"로 기억한다."""
    from stage5 import seed_suggestion

    case = make()
    case.watch(VAGUE, 60)
    seed_suggestion(data_dir, 70, clock.now(), kind="rest", action="notify", target=None)
    assert case.react(70, "study")
    clock.advance(1800)
    began = clock.now()
    case.watch(VAGUE, 60)
    assert {a.category for a in store.activity_between(began, clock.now())} == {"study"}
    assert rows(data_dir, "title_answers")


@pytest.mark.parametrize("value", ["T1", "study"])
def test_asks_when_confidence_low(make, store, clock, value):
    """low 답은 반영하지 않고, 추측으로도 쓰지 않는다."""
    add_todo(store)
    case = make(sdk=FakeSDK(choice(value, confidence="low")))
    case.watch(VAGUE, 480)
    (row,) = case.asked()
    assert row["message"] == "쉬는 중인가요?"
    assert results(store, clock, VAGUE) == {("rest", None)}


def test_my_answer_survives_model_change(make, store, probe, clock):
    add_todo(store)
    give_clue(store, clock, VAGUE)
    sdk = FakeSDK(choice("unknown"))
    case = make(sdk=sdk, llm_model="fake-a:1b")
    case.watch(VAGUE, 480)
    (row,) = case.asked()
    assert case.react(row["id"], "other", "study")

    clock.advance(1800)
    began = clock.now()
    later = make(sdk=sdk, llm_model="fake-b:1b")
    later.watch(VAGUE, 480)
    assert {a.category for a in store.activity_between(began, clock.now())} == {"study"}
    assert len(sdk.requests) == 1 and len(later.asked()) == 1
