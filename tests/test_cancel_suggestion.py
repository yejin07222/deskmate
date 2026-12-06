"""수락한 제안의 시작을 취소 (PLAN.md ⑩-9). 가짜 데이터만.

약속: 취소하면 그 제안에 표시. store.suggestions() 행의 "cancelled"(0/1).
suggestion_outcomes 는 표시된 제안을 모든 집계에서 빼고 "cancelled" 로 개수를 돌려준다.
"""
from stage3 import add_todo, started
from stage5 import seed_suggestion
from test_edit import app, page, post  # noqa: F401  (app 은 fixture)
from conftest import T0
from datetime import timedelta


def accept_and_start(app, store, data_dir, clock, number=1):
    key = add_todo(store)
    seed_suggestion(data_dir, number, clock.now() - timedelta(minutes=1), target=key)
    assert post(app, "/start", key=key) == 303
    store.add_launch(clock.now(), "start", key, [("ours", ("file", "a.docx"), "ok")])
    return key


def marks(store):
    return {s["id"]: s["cancelled"] for s in store.suggestions()}


def test_marked_on_cancel(app, store, data_dir, clock):
    key = accept_and_start(app, store, data_dir, clock)
    seed_suggestion(data_dir, 2, clock.now() - timedelta(hours=2), reaction="accept", target="my:77")
    assert marks(store) == {2: 0, 1: 0}
    assert post(app, "/cancel", key=key) == 303 and started(store) is None
    assert marks(store) == {2: 0, 1: 1}
    assert {s["id"]: s["reaction"] for s in store.suggestions()}[1] == "accept"


def test_not_marked_after_five_minutes(app, store, data_dir, clock):
    key = accept_and_start(app, store, data_dir, clock)
    clock.advance(300)
    assert post(app, "/cancel", key=key) == 409
    assert marks(store) == {1: 0}


def test_outcomes_leave_it_out(app, store, data_dir, clock):
    from deskmate.intervention_metrics import suggestion_outcomes

    for n in range(2, 7):
        seed_suggestion(data_dir, n, T0 + timedelta(hours=n), reaction="accept", target="my:77")
    before = suggestion_outcomes(store)
    key = accept_and_start(app, store, data_dir, clock)
    assert suggestion_outcomes(store)["accept"] == before["accept"] + 1
    assert post(app, "/cancel", key=key) == 303
    after = suggestion_outcomes(store)
    assert after["total"] == before["total"] and after["accept"] == before["accept"]
    assert after["refuse"] == before["refuse"] and after["cancelled"] == 1
    assert before["cancelled"] == 0


def test_report_shows_count(app, store, data_dir, clock, cfg):
    from deskmate import evaluate

    key = accept_and_start(app, store, data_dir, clock)
    assert post(app, "/cancel", key=key) == 303
    report = evaluate.report(store, cfg, clock.now())
    assert report["suggestion"]["cancelled"] == 1
    text = evaluate.render(report)
    assert "수락 후 취소" in text
