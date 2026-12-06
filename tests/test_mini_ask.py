"""미니 아이콘의 질문 알림 (PLAN.md ⑦). 실제 창은 없다.

약속: mini.badge(store, now) -> 답을 기다리는 수, mini.badge_text(n), mini.ask_line(store, now) -> 한 줄 | "",
mini.label_text(store, now) -> 한 줄이 있으면 그것, 없으면 타이머.
"""
from datetime import timedelta

import pytest

from conftest import T0
from stage3 import add_todo, start
from test_edit import app, page  # noqa: F401  (app 은 fixture)


def ask(store, clock, message="가짜 숙제 할까요?", key=None):
    from deskmate.store import to_text

    return store.add_suggestion(
        ts=to_text(clock.now()), kind="next", situation="x", target=key or add_todo(store),
        action="ask", level="quiet", message=message, delivery="sent")


def test_badge_counts_and_falls(store, clock):
    from deskmate import mini

    assert mini.badge(store, clock.now()) == 0
    first, _ = ask(store, clock), ask(store, clock)
    assert mini.badge(store, clock.now()) == 2
    store.react(first, "accept", clock.now(), "start")
    assert mini.badge(store, clock.now()) == 1
    clock.advance(16 * 60)
    assert mini.badge(store, clock.now()) == 0


@pytest.mark.parametrize("n, text", [(0, ""), (1, "1"), (9, "9"), (10, "9+"), (30, "9+")])
def test_badge_text(n, text):
    from deskmate import mini

    assert mini.badge_text(n) == text


@pytest.mark.parametrize("level, seconds, shown", [
    ("quiet", 1, False), ("quiet", 300, False),
    ("normal", 1, True), ("normal", 9, True), ("normal", 11, False), ("normal", 300, False),
    ("strict", 1, True), ("strict", 300, True), ("strict", 14 * 60, True),
    ("strict", 16 * 60, False)])
def test_line_by_level(store, clock, level, seconds, shown):
    from deskmate import coach, mini

    coach.set_level(store, level)
    ask(store, clock)
    clock.advance(seconds)
    assert mini.ask_line(store, clock.now()) == ("가짜 숙제 할까요?" if shown else "")


def test_strict_line_ends_when_answered(store, clock):
    from deskmate import coach, mini

    coach.set_level(store, "strict")
    number = ask(store, clock)
    store.react(number, "refuse", clock.now(), "start")
    assert mini.ask_line(store, clock.now()) == ""


def test_line_replaces_timer(store, clock):
    from deskmate import coach, mini

    coach.set_level(store, "normal")
    start(store, add_todo(store), clock)
    assert mini.label_text(store, clock.now()) == "00:00:00"
    ask(store, clock)
    assert mini.label_text(store, clock.now()) == "가짜 숙제 할까요?"
    clock.advance(11)
    assert mini.label_text(store, clock.now()) == "00:00:11"


def test_long_line_is_cut(store, clock):
    from deskmate import coach, mini

    coach.set_level(store, "strict")
    ask(store, clock, message="가" * 40)
    line = mini.ask_line(store, clock.now())
    assert line == "가" * 23 + "…"


def test_seeing_it_changes_nothing(store, clock):
    from deskmate import coach, intervention_metrics, mini

    coach.set_level(store, "strict")
    ask(store, clock)
    before = (store.suggestions(), store.decisions(), intervention_metrics.suggestion_outcomes(store))
    for _ in range(3):
        mini.badge(store, clock.now()), mini.ask_line(store, clock.now())
        mini.label_text(store, clock.now())
        clock.advance(60)
    assert (store.suggestions(), store.decisions(),
            intervention_metrics.suggestion_outcomes(store)) == before
    assert all(s["reaction"] is None for s in store.suggestions())


def test_window_shows_question_first(app, store, clock):
    ask(store, clock)
    text = page(app)
    top = text[text.index('<section id="top">'):]
    assert "가짜 숙제 할까요?" in top[:top.index("</section>")]
