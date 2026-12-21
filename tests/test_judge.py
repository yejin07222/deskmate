"""18-앞뒤, 19-확실, 제외, 기억, 대체, 확신, 모델, 합격 기준 1번 준비."""
import pytest

from conftest import run_ticks
from stage3 import add_todo, front, start
from stage5 import config, rows
from stage6 import (APP, LECTURE, VAGUE, FakeSDK, choice, give_clue, make_recorder, results,
                    schema_of, watch)

REPORT = "가짜 보고서 작성 - Word"   # 규칙 3
EXPERIMENT = "가짜 실험 정리 - Word"


@pytest.fixture
def cfg(data_dir):
    return config(data_dir)


def recorder(cfg, store, probe, clock, sdk=None):
    return make_recorder(cfg, store, probe, clock, sdk)


@pytest.mark.parametrize("case", ["away", "name", "started", "rest_word", "linked",
                                  "hand_study", "reading", "no_title"])
def test_certain_no_call(cfg, store, probe, clock, case):
    from deskmate import control

    key = add_todo(store)
    sdk = FakeSDK()
    rec = recorder(cfg, store, probe, clock, sdk)
    app, title = APP, VAGUE
    if case == "away":
        probe.idle = 7200
    elif case == "name":
        title = REPORT
    elif case == "started":
        start(store, key, clock)
    elif case == "rest_word":
        title = "가짜 netflix 화면"
    elif case == "linked":
        title = "linked.docx - Word"
        store.link_file(key, "linked.docx", clock.now())
    elif case == "hand_study":
        control.set_hand_study(store, True)
    elif case == "reading":
        app, title, probe.idle = "acrord32.exe", LECTURE + ".pdf", 600
    else:
        title = ""
    watch(rec, probe, clock, title, 420, app=app)

    assert sdk.requests == []


def test_short_title_no_call(cfg, store, probe, clock):
    add_todo(store)
    sdk = FakeSDK()
    rec = recorder(cfg, store, probe, clock, sdk)
    watch(rec, probe, clock, VAGUE, 50)
    watch(rec, probe, clock, REPORT, 30)
    assert sdk.requests == []


@pytest.mark.parametrize("title", [VAGUE, LECTURE])
def test_llm_result_applies_to_whole_stretch(cfg, store, probe, clock, title):
    give_clue(store, clock, title)
    key = add_todo(store)
    sdk = FakeSDK(choice("T1"))
    rec = recorder(cfg, store, probe, clock, sdk)
    watch(rec, probe, clock, title, 330)

    assert len(sdk.requests) == 1
    assert key not in sdk.sent and "T1" in sdk.sent  # 실제 key 는 보내지 않는다
    assert results(store, clock, title) == {("task", key)}
    watch(rec, probe, clock, title, 30)
    assert len(sdk.requests) == 1 and results(store, clock, title) == {("task", key)}


@pytest.mark.parametrize("answer, category", [("study", "study"), ("rest", "rest")])
def test_llm_category(cfg, store, probe, clock, answer, category):
    give_clue(store, clock, VAGUE)
    add_todo(store)
    rec = recorder(cfg, store, probe, clock, FakeSDK(choice(answer)))
    watch(rec, probe, clock, VAGUE, 330)
    assert results(store, clock, VAGUE) == {(category, None)}


@pytest.mark.parametrize("answer", ["T1", "unknown"])
def test_remembered_after_restart(cfg, store, probe, clock, answer):
    give_clue(store, clock, VAGUE)
    add_todo(store)
    sdk = FakeSDK(choice(answer))
    watch(recorder(cfg, store, probe, clock, sdk), probe, clock, VAGUE, 330)
    watch(recorder(cfg, store, probe, clock, sdk), probe, clock, VAGUE, 330)
    assert len(sdk.requests) == 1


def test_memory_of_finished_todo_unused(cfg, store, probe, clock):
    give_clue(store, clock, VAGUE)
    from deskmate import todos

    add_todo(store)
    add_todo(store, "가짜 실험 정리")
    sdk = FakeSDK(choice("T1"))
    rec = recorder(cfg, store, probe, clock, sdk)
    watch(rec, probe, clock, VAGUE, 330)
    ((category, picked),) = results(store, clock, VAGUE)
    assert category == "task" and picked is not None
    todos.set_done(store, picked, True, clock.now())

    sdk.answer = choice("unknown")
    clock.advance(1800)
    began = clock.now()
    watch(recorder(cfg, store, probe, clock, sdk), probe, clock, VAGUE, 330)

    later = store.activity_between(began, clock.now())
    assert all(a.todo_key != picked for a in later)
    assert len(sdk.requests) == 2


@pytest.mark.parametrize("sdk", [
    None, FakeSDK(RuntimeError("x")), FakeSDK(choice("T1"), "refusal"), FakeSDK(choice("T9"))])
def test_without_llm_keeps_rules(cfg, store, probe, clock, sdk):
    add_todo(store)
    rec = recorder(cfg, store, probe, clock, sdk)
    watch(rec, probe, clock, VAGUE, 330)
    assert results(store, clock, VAGUE) == {("rest", None)}


def test_unknown_todo_number_starts_cooldown(cfg, store, probe, clock):
    give_clue(store, clock, VAGUE)
    add_todo(store)
    sdk = FakeSDK(choice("T9"))
    rec = recorder(cfg, store, probe, clock, sdk)
    watch(rec, probe, clock, VAGUE, 330)
    watch(rec, probe, clock, "가짜 다른 화면", 120)
    watch(rec, probe, clock, "가짜 또 다른 화면", 60)
    assert len(sdk.requests) == 1


def test_neighbors_same_todo(cfg, store, probe, clock):
    key = add_todo(store)
    sdk = FakeSDK(choice("rest"))
    rec = recorder(cfg, store, probe, clock, sdk)
    watch(rec, probe, clock, REPORT, 30)
    watch(rec, probe, clock, VAGUE, 120)
    watch(rec, probe, clock, REPORT, 30)

    assert sdk.requests == []
    assert results(store, clock, VAGUE) == {("task", key)}
    sources = {s for (s,) in rows(cfg.data_dir, "judgments", "source")}
    assert sources == {"rules", "neighbor"}


def test_neighbors_differ(cfg, store, probe, clock):
    add_todo(store)
    add_todo(store, "가짜 실험 정리")
    rec = recorder(cfg, store, probe, clock)
    watch(rec, probe, clock, REPORT, 30)
    watch(rec, probe, clock, VAGUE, 120)
    watch(rec, probe, clock, EXPERIMENT, 30)
    assert results(store, clock, VAGUE) == {("rest", None)}


def test_rules_result_saved_and_unchanged(cfg, store, probe, clock):
    """1번 준비: 모든 틱에 classify() 그대로의 값."""
    give_clue(store, clock, VAGUE, LECTURE)
    from deskmate.classify import classify
    from deskmate.todos import list_todos

    add_todo(store)
    rec = recorder(cfg, store, probe, clock, FakeSDK(choice("T1")))
    watch(rec, probe, clock, REPORT, 30)
    watch(rec, probe, clock, "가짜 netflix 화면", 400)
    watch(rec, probe, clock, VAGUE, 330)
    front(probe, APP, LECTURE)
    run_ticks(rec, clock, 66)

    todos = list_todos(store, include_done=True)
    records = store.records_between(clock.now().replace(hour=0), clock.now())
    expected = []
    for r in records:
        got = classify(r.app, r.title, r.presence, todos, cfg, links=store.task_files())
        expected.append((r.ts.isoformat(), got.category, got.todo_key, got.rule))
    saved = rows(cfg.data_dir, "judgments", "ts, rules_category, rules_todo_key, rules_rule")
    assert sorted(saved) == expected
    assert "llm" in {s for (s,) in rows(cfg.data_dir, "judgments", "source")}


def test_confidence_asked_for(cfg, store, probe, clock):
    give_clue(store, clock, VAGUE)
    add_todo(store)
    sdk = FakeSDK(choice("T1"))
    watch(recorder(cfg, store, probe, clock, sdk), probe, clock, VAGUE, 330)

    schema = schema_of(sdk.requests[0])
    assert set(schema["properties"]["confidence"]["enum"]) == {"high", "medium", "low"}
    assert "confidence" in schema["required"]
    assert "확실한 근거가 없으면 unknown" in sdk.sent


@pytest.mark.parametrize("value", ["T1", "study"])
def test_low_confidence_not_used(cfg, store, probe, clock, value):
    give_clue(store, clock, VAGUE)
    add_todo(store)
    sdk = FakeSDK(choice(value, confidence="low"))
    watch(recorder(cfg, store, probe, clock, sdk), probe, clock, VAGUE, 330)
    watch(recorder(cfg, store, probe, clock, sdk), probe, clock, VAGUE, 330)

    assert len(sdk.requests) == 1
    assert results(store, clock, VAGUE) == {("rest", None)}


def test_medium_confidence_used(cfg, store, probe, clock):
    give_clue(store, clock, VAGUE)
    key = add_todo(store)
    sdk = FakeSDK(choice("T1", confidence="medium"))
    watch(recorder(cfg, store, probe, clock, sdk), probe, clock, VAGUE, 330)
    assert results(store, clock, VAGUE) == {("task", key)}


@pytest.mark.parametrize("settings, model", [
    ({}, "gemma3:4b"), ({"llm_model": "fake-model:1b"}, "fake-model:1b")])
def test_model_saved_with_answer(data_dir, store, probe, clock, settings, model):
    give_clue(store, clock, VAGUE)
    add_todo(store)
    cfg = config(data_dir, **settings)
    watch(recorder(cfg, store, probe, clock, FakeSDK(choice("T1"))), probe, clock, VAGUE, 330)
    assert rows(data_dir, "title_cache", "model") == [(model,)]
    assert rows(data_dir, "llm_calls", "model") == [(model,)]


def test_model_change_judges_again(data_dir, store, probe, clock):
    """기억 키에 모델 이름이 들어간다. 되돌리면 예전 답을 다시 쓴다."""
    give_clue(store, clock, VAGUE)
    add_todo(store)
    sdk = FakeSDK(choice("study"))

    def run(model):
        cfg = config(data_dir, llm_model=model)
        clock.advance(1800)
        began = clock.now()
        watch(recorder(cfg, store, probe, clock, sdk), probe, clock, VAGUE, 330)
        return {a.category for a in store.activity_between(began, clock.now())}

    assert run("fake-a:1b") == {"study"}
    sdk.answer = choice("rest")
    assert run("fake-b:1b") == {"rest"}
    assert len(sdk.requests) == 2
    assert sorted(rows(data_dir, "title_cache", "model")) == [("fake-a:1b",), ("fake-b:1b",)]
    assert run("fake-a:1b") == {"study"}
    assert len(sdk.requests) == 2
