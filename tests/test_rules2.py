"""분류 규칙 고치기와 시험용 표본 (PLAN.md ⑫). 가짜 데이터만.

약속:
- classify(..., flow=None|"study"|"rest", after_game=False): 규칙 9 게임, 10 문서와 코딩, 11 브라우저 흐름
- classify.context(history, cfg, ts) -> (flow, after_game)
- labels.draw_test(store, cfg, since, until, seed) -> 개수, store.tune_labels()
- rejudge.predict(store, cfg, row) -> {"rules": (분류, 할 일), "final": (분류, 할 일)}
"""
from datetime import timedelta

import pytest

from conftest import T0, run_ticks
from stage3 import activity, add_todo, front, start
from stage5 import config

GAME = "league of legends.exe"


@pytest.fixture
def cfg(data_dir):
    return config(data_dir, exclude_words=("비밀일기",), rest_words=("netflix",))


def one(cfg, app, title="", presence="active", todos=(), **kw):
    from deskmate.classify import classify

    got = classify(app, title, presence, list(todos), cfg, **kw)
    return got.category, got.rule


@pytest.mark.parametrize("app, title, kw, expected", [
    (GAME, "가짜 강의", {}, ("rest", 9)),
    ("hwp.exe", "제목 없음", {}, ("study", 10)),
    ("WindowsTerminal.exe", "bash", {}, ("study", 10)),
    ("claude.exe", "Claude", {}, ("study", 10)),
    ("code.exe", "main.py", {}, ("study", 10)),
    ("whale.exe", "검색", {}, ("rest", 8)),
    ("whale.exe", "검색", {"flow": "study"}, ("study", 11)),
    ("chrome.exe", "가짜 강의", {"flow": "rest"}, ("rest", 11)),
    ("chrome.exe", "Netflix", {"flow": "study"}, ("rest", 8)),
    ("unknown.exe", "화면", {"flow": "study"}, ("rest", 8)),
])
def test_program_kind(cfg, app, title, kw, expected):
    """1"""
    assert one(cfg, app, title, **kw) == expected


def test_order(cfg):
    """1: 할 일 이름, "시작"한 일, 연결 파일이 먼저. 공부 모드의 빈 화면."""
    from deskmate.todos import Todo

    todo = Todo("my:1", "가짜 보고서 작성", None, "가짜과목A", "task", False)
    assert one(cfg, GAME, "가짜 보고서 작성", todos=[todo]) == ("task", 3)
    assert one(cfg, "hwp.exe", "x", todos=[todo], started="my:1") == ("task", 5)
    assert one(cfg, "excel.exe", "data.xlsx - Excel", todos=[todo],
               links={"data.xlsx": {"my:1"}}) == ("task", 6)
    assert one(cfg, "", "", presence="reading", after_game=True) == ("rest", 9)
    assert one(cfg, "", "", presence="reading") == ("study", 7)


@pytest.mark.parametrize("idle, study, locked, expected", [
    (899, True, False, "reading"), (900, True, False, "away"), (900, True, True, "away"),
    (899, False, False, "reading"), (900, False, False, "away")])
def test_long_idle_is_away(cfg, idle, study, locked, expected):
    """1: (입력 없는 초, 공부 모드). 공부 모드가 아니면 PDF 를 띄운 상태."""
    from deskmate.models import Sample
    from deskmate.presence import decide_presence

    hand_study = not study or locked
    sample = Sample(ts=T0, app="acrord32.exe", title="a.pdf", idle_seconds=idle,
                    locked=locked, audio=())
    assert decide_presence(sample, cfg, hand_study)[0] == expected


def test_context(cfg):
    """1: 직전 10분의 흐름."""
    from deskmate.classify import context
    from deskmate.models import Record

    def record(back, app):
        return Record(T0 - timedelta(seconds=back), app, "", "active", "input")

    assert context([record(600, "hwp.exe"), record(5, "whale.exe")], cfg, T0) == ("study", False)
    assert context([record(601, "hwp.exe")], cfg, T0)[0] is None
    assert context([record(60, "hwp.exe"), record(30, GAME), record(5, "")], cfg, T0) == (
        "rest", True)


def test_recorder_uses_flow(store, probe, clock, recorder):
    """1"""
    front(probe, "whale.exe", "검색")
    run_ticks(recorder, clock, 2)
    assert activity(store)[-1].category == "rest"
    front(probe, "windowsterminal.exe", "bash")
    run_ticks(recorder, clock, 2)
    front(probe, "whale.exe", "검색 2")
    run_ticks(recorder, clock, 2)
    assert (activity(store)[-1].category, activity(store)[-1].rule) == ("study", 11)


def test_recorder_after_game(store, probe, clock, recorder):
    """1"""
    from deskmate import control

    control.set_hand_study(store, True)
    front(probe, GAME, "가짜 게임")
    run_ticks(recorder, clock, 2)
    front(probe, "", "")
    probe.idle = 300
    run_ticks(recorder, clock, 2)
    assert activity(store)[-1].category == "rest"


# ---- 시험용 표본 ----

def seed(store, day, hour, app, category, count, presence="active", reason="input",
         title="가짜 창", rule=8, todo_key=None, step=700, start_at=0):
    from deskmate.models import Activity, Record

    base = T0.replace(day=day, hour=hour, minute=0, second=0)
    times = [base + timedelta(seconds=start_at + step * i) for i in range(count)]
    store.insert_records([Record(t, app, f"{title} {day} {hour} {i}", presence, reason)
                          for i, t in enumerate(times)])
    store.add_activities([Activity(t, category, todo_key, rule) for t in times])
    store.add_judgments([(t, category, todo_key, rule, False) for t in times])
    return times


def fill(store):
    for day in (3, 5, 16, 18):
        for hour in (1, 7, 13, 19):
            for category in ("study", "rest", "away"):
                seed(store, day, hour, "x.exe", category, 25, step=5 if day == 18 else 100,
                     start_at={"study": 0, "rest": 1200, "away": 2500}[category])


def old_labels(store):
    times = [T0.replace(day=18, hour=13, minute=0) + timedelta(seconds=5 * i) for i in range(3)]
    store.add_labels([(t.isoformat(), "2/study", 1.0) for t in times])
    store.set_label(times[0].isoformat(), "study", None, T0.isoformat())


SINCE, UNTIL = T0.replace(day=3, hour=0), T0.replace(day=16, hour=23, minute=59, second=59)


def test_draw(store, cfg):
    """2"""
    from deskmate import labels

    fill(store)
    old_labels(store)
    before = store.labels()
    assert labels.draw_test(store, cfg, SINCE, UNTIL, 7) == 200
    drawn = store.labels()
    assert store.tune_labels() == before
    assert all(SINCE.isoformat() <= i["ts"] <= UNTIL.isoformat() for i in drawn)
    assert all(i["category"] is None for i in drawn)
    assert labels.summary(store)["seed"] == 7
    assert labels.period(store) == (SINCE, UNTIL)
    store.set_label(drawn[0]["ts"], "rest", None, T0.isoformat())
    assert labels.draw_test(store, cfg, SINCE, UNTIL, 7) == 200
    assert store.labels()[0]["category"] == "rest" and store.tune_labels() == before
    labels.answer(store, cfg, drawn[1]["ts"], "skip", T0)
    assert len(store.labels()) == 201
    assert not {i["ts"] for i in store.labels()} & {i["ts"] for i in before}


def test_draw_needs_enough(store, cfg):
    """2"""
    from deskmate import labels

    old_labels(store)
    assert labels.draw_test(store, cfg, SINCE, UNTIL, 7) == 0
    assert len(store.labels()) == 3 and store.tune_labels() == []


# ---- 다시 판단과 보고서 ----

def rows_by_ts(store):
    return {r["ts"]: r for r in store.judged_all()}


def predict(store, cfg, ts):
    from deskmate import rejudge

    return rejudge.predict(store, cfg, rows_by_ts(store)[ts.isoformat()])


def test_rejudge(store, cfg):
    """3"""
    doc = seed(store, 5, 9, "hwp.exe", "rest", 1)[0]
    web = seed(store, 5, 9, "whale.exe", "rest", 1, start_at=30)[0]
    named = seed(store, 5, 9, "hwp.exe", "task", 1, start_at=60, rule=3, todo_key="my:1")[0]
    seed(store, 5, 10, GAME, "rest", 2, step=5)
    after = seed(store, 5, 10, "", "study", 1, presence="reading", reason="hand_study", rule=7,
                 start_at=30)[0]
    idle = seed(store, 5, 14, "x.exe", "study", 150, presence="reading", reason="hand_study",
                rule=7, step=5)
    stored = store.judged_all()
    assert predict(store, cfg, doc) == {"rules": ("study", None), "final": ("study", None)}
    assert predict(store, cfg, web)["final"] == ("study", None)
    assert predict(store, cfg, named)["final"] == ("task", "my:1")
    assert predict(store, cfg, after)["final"] == ("rest", None)
    assert predict(store, cfg, idle[0])["final"] == ("study", None)
    assert predict(store, cfg, idle[-1])["final"] == ("away", None)  # 180초 + 149틱
    assert store.judged_all() == stored


def test_report(store, cfg, clock):
    """3"""
    from deskmate import evaluate, labels

    key = add_todo(store, "가짜 비밀 과제")
    fill(store)
    old_labels(store)
    labels.draw_test(store, cfg, SINCE, UNTIL, 7)
    for item in store.labels()[:4]:
        store.set_label(item["ts"], "study", None, T0.isoformat())
    got = evaluate.report(store, cfg, clock.now())
    c = got["classification"]
    assert c["labeled"] == 4
    assert set(c["rejudged"]) == {"rules", "final"}
    assert sum(c["wrong"]["final"].values()) == 4 - round(c["final"]["accuracy"] * 4)
    assert got["tune"]["labeled"] == 1
    text = evaluate.render(got)
    for part in ("기록 당시", "고친 규칙", "틀린 방향", "고치기용", "시드 7"):
        assert part in text, part
    assert "가짜 창" not in text and "가짜 비밀 과제" not in text and key not in text


def test_program_study_can_still_be_narrowed(store, cfg, clock):
    """1: 문서와 코딩의 "공부"는 AI 와 앞뒤 흐름이 할 일로 좁힐 수 있고, 게임의 휴식은 아니다."""
    from deskmate.judge import Judge
    from deskmate.models import Activity, Record

    key = add_todo(store)
    for back, app, category, rule, vague in ((2, "hwp.exe", "study", 10, True),
                                             (1, GAME, "rest", 9, False)):
        ts = clock.now() - timedelta(seconds=5 * back)
        record = Record(ts, app, "가짜 창", "active", "input")
        store.insert_records([record])
        store.add_activities([Activity(ts, category, None, rule)])
        Judge(store, cfg).apply([record], [Activity(ts, category, None, rule)])
        assert bool(store.judged_between(ts, ts)[0]["vague"]) is vague, app
    assert key
