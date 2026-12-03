"""43 — 합격 기준 1~5 (1 분류, 2 작업 환경, 3 이어하기, 4 반복 일, 5 제안). 가짜 데이터만.

약속:
- evaluate.report(store, cfg, now) -> {
    "classification": {"labeled", "enough", "passed", "rules", "final", "programs":
        {"accuracy", "weighted"}, "models": {이름: {"accuracy", "weighted", "missing"}}},
    "environment": {"launches", "missed", "unneeded", "closed_fast", "redo_missed",
        "redo_unneeded"},
    "resume": {"count", "opened", "used", "ratio", "enough", "passed"},
    "routine": {"answered", "yes", "ratio", "enough", "passed"},
    "suggestion": {"total", "accept", ..., "first10", "last10", "enough", "passed"},
    "review": {...}}
- evaluate.run_models(store, cfg, clock, models, allow_api=False, key=None, sdk=None,
  transport=None) -> {이름: {"asked", "failed"}}. claude-* 는 allow_api 없으면 ValueError
- evaluate.render(report) -> str, evaluate.save(report, data_dir, now) -> Path
- CLI: python -m deskmate eval [--models a,b] [--allow-api]
"""
from datetime import timedelta

import pytest

from lms_fakes import copy_project, run_cli
from stage3 import add_todo
from stage5 import at, config, seed_activity, seed_routine, seed_suggestion
from stage6 import FakeSDK, choice


@pytest.fixture
def cfg(data_dir):
    return config(data_dir, exclude_words=("비밀일기",))


def report(store, cfg, clock):
    from deskmate import evaluate

    return evaluate.report(store, cfg, clock.now())


def tick(store, number, answer, rules="rest", final="rest", app="fakeapp.exe", title=None,
         vague=False, weight=1.0):
    """정답이 붙은 틱 하나. answer 등은 "study"|"rest"|"away"|할 일 key|None(안 붙임)."""
    from deskmate.models import Activity, Record

    ts = at(8, day=-2) + timedelta(seconds=20 * number)

    def split(value):
        return ("task", value) if value and ":" in value else (value, None)

    store.insert_records([Record(ts, app, title or f"가짜 창 {number}", "active", "input")])
    store.add_activities([Activity(ts, *split(final), 8)])
    store.add_judgments([(ts, *split(rules), 8, vague)])
    store.add_labels([(ts.isoformat(), "1/rest", weight)])
    if answer:
        store.set_label(ts.isoformat(), *split(answer), at(9).isoformat())
    return ts


def test_classification_by_hand(store, cfg, clock):
    tick(store, 1, "study", rules="study", final="study", app="winword.exe", weight=3)
    tick(store, 2, "my:1", rules="rest", final="my:1")
    tick(store, 3, "rest", rules="rest", final="study")
    tick(store, 4, "my:2", rules="my:1", final="my:1")  # 다른 할 일은 틀림
    tick(store, 5, None)
    tick(store, 6, "skip")
    got = report(store, cfg, clock)["classification"]
    assert got["labeled"] == 4 and got["enough"] is False and got["passed"] is False
    assert got["rules"]["accuracy"] == pytest.approx(2 / 4)
    assert got["rules"]["weighted"] == pytest.approx(4 / 6)
    assert got["final"]["accuracy"] == pytest.approx(2 / 4)
    assert got["programs"]["accuracy"] == pytest.approx(2 / 4)  # 1(공부), 3(휴식)
    assert got["models"] == {}


@pytest.mark.parametrize("final_right, rules_right, passed", [
    (160, 100, True), (139, 100, False), (160, 160, False)])
def test_classification_passed(store, cfg, clock, final_right, rules_right, passed):
    for n in range(200):
        tick(store, n, "study", rules="study" if n < rules_right else "rest",
             final="study" if n < final_right else "rest")
    got = report(store, cfg, clock)["classification"]
    assert got["enough"] is True and got["passed"] is passed


def launch(store, ts, source, ours, previous=(), failed=()):
    rows = [("ours", item, "ok") for item in ours]
    rows += [("ours", item, "failed") for item in failed]
    rows += [("all_previous", item, "") for item in previous]
    return store.add_launch(ts, source, "my:1", rows)


def used(store, ts, minute, name):
    """ts 에서 minute 분 뒤까지의 1분 동안 name 파일을 앞에 뒀다."""
    seed_activity(store, ts + timedelta(minutes=minute), 1, category="task", todo_key="my:1",
                  app="fakeapp.exe", title=name, file=name)


A, B, C = ("file", "a.txt"), ("file", "b.txt"), ("file", "c.txt")


def test_environment(store, cfg, clock, data_dir):
    ts = at(9, day=-1)
    launch(store, ts, "start", [A, B], previous=[A, C])
    used(store, ts, 3, "a.txt")
    launch(store, at(11, day=-1), "suggestion", [A])
    launch(store, at(13, day=-1), "resume", [A], previous=[C])  # 기준 2 가 아님
    auto = launch(store, at(14, day=-1), "suggestion", [A], previous=[C])  # 저절로 연 것
    seed_suggestion(data_dir, 1, at(14, day=-1), action="open")
    store.set_suggestion_launch(1, auto)
    launch(store, clock.now() - timedelta(minutes=5), "start", [A], previous=[C])  # 아직
    got = report(store, cfg, clock)["environment"]
    assert got["launches"] == 2
    assert (got["missed"], got["unneeded"], got["closed_fast"]) == (0, 2, 0)
    assert (got["redo_missed"], got["redo_unneeded"]) == (0, 1)


def resumes(store, count, used_each):
    names = [f"f{i}.txt" for i in range(5)]
    for n in range(count):
        ts = at(0, day=-3) + timedelta(hours=n)
        launch(store, ts, "resume", [("file", f) for f in names] + [("url", "https://x.invalid")],
               failed=[("file", "broken.txt")])
        for i, name in enumerate(names[:used_each]):
            used(store, ts, i + 2, name)


@pytest.mark.parametrize("count, used_each, enough, passed", [
    (10, 4, True, True), (10, 3, True, False), (9, 5, False, False)])
def test_resume(store, cfg, clock, count, used_each, enough, passed):
    resumes(store, count, used_each)
    launch(store, at(15, day=-1), "resume", [])  # 하나도 안 연 것
    launch(store, at(17, day=-1), "resume", [A])  # 일시정지가 낀 것
    store.add_event(at(17, 2, day=-1), "pause")
    got = report(store, cfg, clock)["resume"]
    assert (got["count"], got["opened"], got["used"]) == (count, count * 5, count * used_each)
    assert got["ratio"] == pytest.approx(used_each / 5)
    assert got["enough"] is enough and got["passed"] is passed


@pytest.mark.parametrize("answers, passed", [
    ((1, 1, 1, 1, 0), True), ((1, 1, 1, 0, 0), False), ((1, 1, 1, 1), False)])
def test_routine(store, cfg, clock, data_dir, answers, passed):
    for number, answer in enumerate(answers, 1):
        seed_routine(data_dir, number, value=f"app{number}.exe", answer=answer)
    assert report(store, cfg, clock)["routine"]["passed"] is passed


@pytest.mark.parametrize("first, last, passed", [
    (["ignore"] * 4 + ["accept"] * 6, ["accept"] * 9 + ["refuse"], True),
    (["accept"] * 10, ["accept"] * 10, False),  # 뒤가 더 낮지 않다
    (["ignore"] * 10, ["later"] * 10, False),  # 수락이 절반이 안 된다
])
def test_suggestion(store, cfg, clock, data_dir, first, last, passed):
    for number, reaction in enumerate(first + last, 1):
        seed_suggestion(data_dir, number, at(0, day=-3) + timedelta(hours=number),
                        reaction=reaction)
    got = report(store, cfg, clock)["suggestion"]
    assert got["total"] == 20 and got["passed"] is passed


def vague(store, key, count=3, **values):
    return [tick(store, n, key, final="rest", vague=True, **values) for n in range(count)]


def run(store, cfg, clock, sdk, models=("fake-model",), **extra):
    from deskmate import evaluate

    return evaluate.run_models(store, cfg, clock, models, sdk=sdk, transport=sdk, **extra)


def test_models(store, data_dir, clock):
    cfg = config(data_dir, llm_daily_limit=1, exclude_words=("비밀일기",))
    key = add_todo(store)
    vague(store, key)
    tick(store, 10, "rest", title="비밀일기 보기", vague=True)
    tick(store, 11, "rest", title="확실한 창")
    store.set_done_mark(key, True, at(9).isoformat())  # 그 틱 뒤에 끝낸 일도 후보
    sdk = FakeSDK(choice("T1"))
    assert run(store, cfg, clock, sdk, ("good-model",)) == {"good-model": {"asked": 3,
                                                                          "failed": 0}}
    assert "비밀일기" not in sdk.sent and "확실한 창" not in sdk.requests[0]["body"]["messages"][1][
        "content"].split('"around"')[0]
    run(store, cfg, clock, FakeSDK(choice("T1", confidence="low")), ("unsure-model",))
    assert store.llm_call_count(clock.now().date().isoformat()) == 0  # 상한에 안 센다

    got = report(store, cfg, clock)["classification"]
    assert got["models"]["good-model"]["accuracy"] == pytest.approx(1.0)
    assert got["models"]["unsure-model"]["accuracy"] == got["rules"]["accuracy"]
    assert got["models"]["good-model"]["missing"] == 0

    again = FakeSDK(choice("T1"))
    run(store, cfg, clock, again, ("good-model",))
    assert again.requests == []  # 저장한 답은 다시 묻지 않는다


def test_examples_only_before(store, cfg, clock):
    key = add_todo(store)
    vague(store, key, 1)
    store.save_title_answer("fakeapp.exe", "나중에 답한 창", "study", None, at(9).isoformat())
    sdk = FakeSDK(choice("T1"))
    run(store, cfg, clock, sdk)
    assert "나중에 답한 창" not in sdk.sent


def test_model_failures(store, cfg, clock):
    key = add_todo(store)
    vague(store, key, 6)
    sdk = FakeSDK(status=500)
    assert run(store, cfg, clock, sdk)["fake-model"] == {"asked": 0, "failed": 3}
    assert len(sdk.requests) == 3
    assert report(store, cfg, clock)["classification"]["models"] == {}


def test_api_needs_permission(store, cfg, clock):
    vague(store, add_todo(store), 1)
    sdk = FakeSDK(choice("T1"))
    with pytest.raises(ValueError):
        run(store, cfg, clock, sdk, ("claude-haiku-5-5",), key="FAKE-KEY")
    assert sdk.requests == []
    run(store, cfg, clock, sdk, ("claude-haiku-5-5",), key="FAKE-KEY", allow_api=True)
    assert len(sdk.requests) == 1 and sdk.clients


def test_output(store, cfg, clock, data_dir):
    from deskmate import evaluate

    tick(store, 1, add_todo(store, title="가짜 과제 제목"), title="가짜 창 제목")
    got = report(store, cfg, clock)
    text = evaluate.render(got)
    for heading in ("1 분류", "2 작업 환경", "3 이어하기", "4 반복 일", "5 제안",
                    "아직 판단하기 이름"):
        assert heading in text
    assert text.index("1 분류") < text.index("3 이어하기") < text.index("5 제안")
    assert "가짜 창 제목" not in text and "가짜 과제 제목" not in text
    path = evaluate.save(got, data_dir, clock.now())
    assert path.parent == data_dir / "eval" and path.suffix == ".md"
    assert path.read_text(encoding="utf-8") == text


def test_cli(tmp_path):
    project = copy_project(tmp_path)
    done = run_cli(project, "eval")
    assert done.returncode == 0, done.stderr
    assert "1 분류" in done.stdout
    assert len(list((project / "data" / "eval").glob("*.md"))) == 1
    assert run_cli(project, "eval", "--models", "claude-haiku-5-5").returncode == 2
