"""요구사항 53 — 자동 시작 (PLAN.md 9단계). 기록기 틱으로 확인한다."""
from datetime import timedelta
from urllib.parse import urlencode

import pytest

from conftest import run_ticks
from stage3 import Opener, add_todo, front, start, started

FIVE = 60  # 5분 틱 수. 이보다 많아야 잡힌다.
NAMED = ("winword.exe", "가짜 보고서 작성 - Word")
LINKED = ("winword.exe", "report.docx - Word")
NETFLIX = ("chrome.exe", "Netflix - Chrome")
VAGUE = ("chrome.exe", "알 수 없는 화면 - Chrome")
AUTO = "자동으로 시작됨"


def work(probe, recorder, clock, window=NAMED, ticks=FIVE + 1):
    front(probe, *window)
    run_ticks(recorder, clock, ticks)


def app(cfg, store, clock):
    from deskmate import web

    return web.App(store, cfg, clock, Opener(), lambda: ())


def request(app, method="GET", route="/", **form):
    headers = {"Host": f"127.0.0.1:{app.cfg.web_port}"}
    return app.handle(method, route, headers, urlencode(form).encode())


def page(app):
    return request(app)[2].decode("utf-8")


def test_after_five_minutes(store, probe, clock, recorder):
    """1"""
    key = add_todo(store)
    began = clock.now()
    work(probe, recorder, clock, ticks=FIVE)
    assert started(store) is None
    work(probe, recorder, clock, ticks=1)
    assert started(store) == key
    assert store.get_state("session_since") == began.isoformat()


def test_linked_file(store, probe, clock, recorder):
    """1: 규칙 6"""
    key = add_todo(store)
    store.link_file(key, "report.docx", clock.now())
    work(probe, recorder, clock, LINKED)
    assert started(store) == key


SHORT = 12  # 1분 틱 수. 이보다 많이 끼면 처음부터.


@pytest.mark.parametrize("window", [NETFLIX, VAGUE])
def test_short_interruption_continues(store, probe, clock, recorder, window):
    """보완 1: 끼어든 1분은 5분에 넣지 않는다."""
    key = add_todo(store)
    began = clock.now()
    work(probe, recorder, clock, ticks=40)
    work(probe, recorder, clock, window, ticks=SHORT)
    work(probe, recorder, clock, ticks=FIVE - 40)
    assert started(store) is None
    work(probe, recorder, clock, ticks=1)
    assert started(store) == key
    assert store.get_state("session_since") == began.isoformat()


@pytest.mark.parametrize("between", ["rest", "other", "gap"])
def test_long_interruption_restarts_count(store, probe, clock, recorder, between):
    """2, 보완 1"""
    key = add_todo(store)
    work(probe, recorder, clock, ticks=40)
    if between == "gap":
        recorder.store.add_event(clock.now(), "pause")
        clock.advance(60)
        recorder.store.add_event(clock.now() - timedelta(seconds=1), "resume")
    else:
        work(probe, recorder, clock, NETFLIX if between == "rest" else VAGUE, ticks=SHORT + 1)
    work(probe, recorder, clock, ticks=FIVE)
    assert started(store) is None
    work(probe, recorder, clock, ticks=1)
    assert started(store) == key


def test_guesses_are_not_evidence(cfg, store, probe, clock):
    """2: 판단기(내 답, LLM, 앞뒤)가 할 일로 정한 틱"""
    from deskmate.judge import Judge, title_key
    from deskmate.recorder import Recorder

    key = add_todo(store)
    store.save_title_answer(*title_key(*VAGUE), "task", key, clock.now())
    recorder = Recorder(cfg, store, probe, clock, judge=Judge(store, cfg))
    work(probe, recorder, clock, VAGUE, ticks=2 * FIVE)

    ticks = store.activity_between(clock.now() - timedelta(hours=1), clock.now())
    assert {t.todo_key for t in ticks} == {key}  # 분류는 바뀌었지만
    assert started(store) is None


def test_done_todo_is_not_started(store, probe, clock, recorder):
    """1: 남은 할 일만"""
    from deskmate import todos

    todos.set_done(store, add_todo(store), True, clock.now())
    work(probe, recorder, clock)
    assert started(store) is None


def test_keeps_started_task(store, probe, clock, recorder):
    """3"""
    add_todo(store)
    other = add_todo(store, "가짜 실험 정리")
    start(store, other, clock)
    front(probe, "winword.exe", "fresh.docx - Word")
    run_ticks(recorder, clock, FIVE + 1)
    assert started(store) == other
    assert AUTO not in page(app(recorder.cfg, store, clock))


HALF_HOUR = 360  # 30분 틱 수


def finish(cfg, store, clock, key):
    web = app(cfg, store, clock)
    assert request(web, "POST", "/finish", token=web.token, key=key)[0] == 303


def finished(cfg, store, probe, clock, recorder):
    """자동으로 잡힌 뒤 "끝내기"를 누른 할 일."""
    key = add_todo(store)
    work(probe, recorder, clock)
    assert started(store) == key
    finish(cfg, store, clock, key)
    return key


def away(probe, recorder, clock, kind, ticks):
    if kind == "away":
        probe.idle = 600.0
        work(probe, recorder, clock, ("explorer.exe", "바탕 화면"), ticks)
        probe.idle = 0.0
    else:
        window = {"rest": NETFLIX, "study": ("chrome.exe", "가짜 강의 - Chrome"),
                  "task": ("winword.exe", "가짜 실험 정리 - Word")}[kind]
        work(probe, recorder, clock, window, ticks)
    last = recorder.store.activity_between(clock.now() - timedelta(hours=1), clock.now())[-1]
    assert last.category == kind


def test_finish_blocks_half_hour(cfg, store, probe, clock, recorder):
    """보완 2"""
    key = finished(cfg, store, probe, clock, recorder)
    work(probe, recorder, clock, ticks=HALF_HOUR + FIVE)
    assert started(store) is None
    work(probe, recorder, clock, ticks=1)
    assert started(store) == key


@pytest.mark.parametrize("kind", ["rest", "away", "study", "task"])
def test_long_break_lifts_block(cfg, store, probe, clock, recorder, kind):
    """보완 3"""
    key = finished(cfg, store, probe, clock, recorder)
    if kind == "task":
        add_todo(store, "가짜 실험 정리")
    away(probe, recorder, clock, kind, FIVE + 1)
    if kind == "task":  # 다른 할 일은 자동으로 잡혔다가, 돌아오면 끝난다
        work(probe, recorder, clock, ticks=1)
    work(probe, recorder, clock, ticks=FIVE)
    if kind != "task":
        assert started(store) is None
        work(probe, recorder, clock, ticks=1)
    else:
        work(probe, recorder, clock, ticks=1)
    assert started(store) == key


def test_short_break_keeps_block(cfg, store, probe, clock, recorder):
    """보완 3: 5분까지는 풀리지 않고, 중간에 돌아오면 다시 잰다."""
    finished(cfg, store, probe, clock, recorder)
    for _ in range(2):
        away(probe, recorder, clock, "rest", FIVE)
        work(probe, recorder, clock, ticks=1)
    work(probe, recorder, clock, ticks=FIVE + 1)
    assert started(store) is None


def test_block_survives_restart_and_is_per_todo(cfg, store, probe, clock, recorder):
    """보완 4"""
    from deskmate.recorder import Recorder

    finished(cfg, store, probe, clock, recorder)
    again = Recorder(cfg, store, probe, clock)
    work(probe, again, clock)
    assert started(store) is None

    other = add_todo(store, "가짜 실험 정리")
    work(probe, again, clock, ("winword.exe", "가짜 실험 정리 - Word"))
    assert started(store) == other


def test_survives_restart(cfg, store, probe, clock, recorder):
    """3"""
    from deskmate.recorder import Recorder

    key = add_todo(store)
    work(probe, recorder, clock, ticks=40)
    work(probe, Recorder(cfg, store, probe, clock), clock, ticks=21)
    assert started(store) == key


def test_page_and_evaluation(cfg, store, probe, clock, recorder):
    """4"""
    from deskmate import evaluate

    key = add_todo(store)
    work(probe, recorder, clock)
    web = app(cfg, store, clock)
    text = page(web)
    assert AUTO in text and ">끝내기</button>" in text
    assert store.launches() == []
    later = clock.now() + timedelta(days=1)
    assert evaluate.report(store, cfg, later)["environment"]["launches"] == 0

    request(web, "POST", "/start", token=web.token, key=key)
    assert AUTO not in page(web)
