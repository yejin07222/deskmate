"""단서 없는 화면은 LLM 에 맡기지 않기 (PLAN.md ⑱). 가짜 데이터와 가짜 LLM 만 쓴다.

약속: clue.has_clue(store, title, file, todos) -> bool,
store.judged_all() 의 각 줄에 "source" 가 있다.
"""
import pytest

from stage3 import add_todo
from stage5 import config, seed_activity
from stage6 import APP, VAGUE, FakeSDK, choice, make_recorder, results, watch
from test_ask_back import Case as AskCase

CLUE = "가짜과목A 영상 모음"  # 제목에 과목 이름 (규칙 7 의 공부 추측, 애매함)


@pytest.fixture
def cfg(data_dir):
    return config(data_dir)


def todos_of(store, now):
    from deskmate import todos

    return todos.list_todos(store, now=now)


def test_clue_places(store, clock):
    """1"""
    from deskmate import clue

    add_todo(store, "가짜 실험 정리", course="가짜과목A")
    todos = todos_of(store, clock.now())
    assert clue.has_clue(store, CLUE, None, todos)
    assert clue.has_clue(store, "빈 문서", "가짜 실험 정리 초안.hwp", todos)
    store.save_file("메모.txt", r"C:\가짜 실험 정리\메모.txt", clock.now())
    assert clue.has_clue(store, "메모 - 편집기", "메모.txt", todos)
    assert not clue.has_clue(store, VAGUE, None, todos)
    assert not clue.has_clue(store, "빈 문서", "빈 문서.hwp", todos)
    assert not clue.has_clue(store, "", None, todos)


def test_clue_in_tab_address(store, clock):
    """1"""
    from deskmate import clue

    key = add_todo(store, "가짜 실험 정리", course="가짜과목A")
    store.see_web_tab(key, "whale.exe", "가짜 페이지", "front", clock.now(), 10)
    (tab,) = store.web_tabs(key)
    store.set_web_tab_url(tab["id"], "https://example.com/가짜과목A/week3")
    todos = todos_of(store, clock.now())
    assert clue.has_clue(store, "가짜 페이지 - Whale", None, todos)
    assert not clue.has_clue(store, "다른 페이지 - Whale", None, todos)


def test_no_clue_no_call(cfg, store, probe, clock):
    """2"""
    add_todo(store)
    sdk = FakeSDK(choice("T1"))
    rec = make_recorder(cfg, store, probe, clock, sdk)
    watch(rec, probe, clock, VAGUE, 330)
    assert sdk.requests == []
    assert results(store, clock, VAGUE) == {("rest", None)}


def test_clue_calls_llm(cfg, store, probe, clock):
    """2"""
    key = add_todo(store)
    sdk = FakeSDK(choice("T1"))
    rec = make_recorder(cfg, store, probe, clock, sdk)
    watch(rec, probe, clock, CLUE, 330)
    assert len(sdk.requests) == 1
    assert results(store, clock, CLUE) == {("task", key)}


def test_no_clue_asks_without_waiting(store, probe, clock, data_dir):
    """3"""
    add_todo(store)
    sdk = FakeSDK(choice("T1"))
    case = AskCase(store, probe, clock, data_dir, sdk=sdk)
    case.watch(VAGUE, 110)
    assert case.asked() == []
    case.watch(VAGUE, 20)
    ((row),) = case.asked()
    assert row["message"] == "쉬는 중인가요?" and sdk.requests == []


def test_no_clue_ask_limit(store, probe, clock, data_dir):
    """3"""
    add_todo(store)
    case = AskCase(store, probe, clock, data_dir, sdk=FakeSDK(), ask_daily_limit=1)
    case.watch(VAGUE, 140)
    case.watch("가짜 다른 영상 모음", 140)
    assert len(case.asked()) == 1


@pytest.mark.parametrize("title, used", [(VAGUE, False), (CLUE, True)])
def test_memory_only_with_clue(cfg, store, probe, clock, title, used):
    """4"""
    key = add_todo(store)
    sdk = FakeSDK(choice("unknown"))
    rec = make_recorder(cfg, store, probe, clock, sdk)
    store.cache_title(APP, title, rec.judge.llm.model, "task", key, clock.now())
    watch(rec, probe, clock, title, 330)
    got = results(store, clock, title)
    assert (("task", key) in got) is used


def test_prompt_and_schema(cfg, store, probe, clock):
    """5"""
    from deskmate.llm import SYSTEM

    text = SYSTEM["classify"]
    assert "순서" in text and "rest" in text and "unknown" in text
    add_todo(store)
    sdk = FakeSDK(choice("rest"))
    rec = make_recorder(cfg, store, probe, clock, sdk)
    watch(rec, probe, clock, CLUE, 330)
    enum = sdk.requests[0]["body"]["format"]["properties"]["choice"]["enum"]
    assert {"study", "rest", "unknown"} <= set(enum)
    assert results(store, clock, CLUE) == {("rest", None)}


def test_rejudge_returns_to_rules(cfg, store, clock):
    """6"""
    from deskmate import rejudge

    key = add_todo(store)
    seed_activity(store, clock.now(), 1, "rest", app=APP, title=VAGUE)
    first = store.records_between(clock.now().replace(hour=0), clock.now())[0].ts
    store.add_judgments([(first, "rest", None, 8, True)])
    store.set_judged([first.isoformat(timespec="seconds")], "task", key, "llm")
    (row,) = [r for r in store.judged_all() if r["source"] == "llm"]
    got = rejudge.predict(store, cfg, row)
    assert got["final"] == got["rules"] == ("rest", None)
