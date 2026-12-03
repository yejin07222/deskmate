"""합격 기준 4, 5 — 저장된 기록만으로 계산한다."""
from datetime import timedelta

import pytest

from lms_fakes import insert
from stage5 import at, seed_activity, seed_routine, seed_suggestion


@pytest.mark.parametrize("answers, enough, ratio", [
    ((1, 1, 1, 0), False, 0.75), ((1, 1, 1, 0, 0), True, 0.6)])
def test_routine_accuracy(store, data_dir, answers, enough, ratio):
    from deskmate.intervention_metrics import routine_accuracy

    for number, answer in enumerate(answers, 1):
        seed_routine(data_dir, number, value=f"app{number}.exe", answer=answer)
    got = routine_accuracy(store)
    assert (got["answered"], got["yes"]) == (len(answers), sum(answers))
    assert got["enough"] is enough and got["ratio"] == pytest.approx(ratio)


def _seed(data_dir, reactions, delivery="sent", base=0):
    for number, reaction in enumerate(reactions, base + 1):
        seed_suggestion(data_dir, number, at(9) + timedelta(hours=number), reaction=reaction,
                        delivery=delivery)


def test_outcomes(store, data_dir):
    from deskmate.intervention_metrics import suggestion_outcomes

    first = ["ignore"] * 4 + ["refuse"] * 2 + ["correct"] + ["accept"] * 3
    middle = ["accept"] * 5
    last = ["accept"] * 6 + ["later"] * 2 + ["ignore"] * 2
    _seed(data_dir, first + middle + last)
    _seed(data_dir, ["ignore"] * 5, delivery="failed", base=100)

    got = suggestion_outcomes(store)
    assert got["total"] == 25
    assert (got["accept"], got["later"], got["ignore"]) == (14, 2, 6)
    assert (got["refuse"], got["correct"]) == (3, 1)  # refuse 에 correct 포함
    assert got["enough"] is True and got["passed"] is True
    assert got["first10"] == pytest.approx(0.7)
    assert got["last10"] == pytest.approx(0.2)


def test_not_enough(store, data_dir):
    from deskmate.intervention_metrics import suggestion_outcomes

    _seed(data_dir, ["accept"] * 19)
    _seed(data_dir, ["accept"] * 5, delivery="failed", base=100)
    got = suggestion_outcomes(store)
    assert got["total"] == 19 and got["enough"] is False


# 6단계 — 개입 검토 결과
def _review(data_dir, store, number, minute, send, done, kind="next"):
    """done: 검토 뒤 15분 안에 그 할 일을 1분 넘게 했다."""
    ts = at(9, minute)
    if send is not None and send:
        seed_suggestion(data_dir, number, ts, kind=kind, target=f"my:{number}")
    insert(data_dir, "reviews", ts=ts.isoformat(), kind=kind, target=f"my:{number}",
           rule_action="ask", llm_send=send, reason="가짜 이유", message="가짜 문구",
           suggestion_id=number if send else None)
    if done:
        seed_activity(store, ts + timedelta(minutes=5), 2, category="task",
                      todo_key=f"my:{number}")


def test_review_outcomes(store, data_dir):
    from deskmate.intervention_metrics import review_outcomes

    _review(data_dir, store, 1, 0, 0, True)
    _review(data_dir, store, 2, 20, 0, False)
    _review(data_dir, store, 3, 40, 1, True)
    _review(data_dir, store, 4, 59, None, True, kind="risk")  # 위험 알림은 세지 않는다
    got = review_outcomes(store)
    assert (got["blocked"], got["sent"]) == (2, 1)
    assert got["blocked_done"] == pytest.approx(0.5)
    assert got["sent_done"] == pytest.approx(1.0)


def test_ask_back_not_in_outcomes(store, data_dir):
    """되묻기는 제안이 아니라 확인 질문."""
    from deskmate.intervention_metrics import suggestion_outcomes

    seed_suggestion(data_dir, 1, at(9), reaction="accept")
    seed_suggestion(data_dir, 2, at(10), kind="classify", reaction="refuse")
    assert suggestion_outcomes(store)["total"] == 1
