"""합격 기준 4, 5 — 저장된 기록만으로 계산한다."""
from datetime import timedelta

import pytest

from stage5 import at, seed_routine, seed_suggestion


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
