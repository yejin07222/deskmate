"""요구사항 4 — 1시간 넘게 입력이 없다가 돌아오면 한 번 묻고 기록을 고친다."""
import time

import pytest

from conftest import all_records, make_config, run_ticks, wait_until


class Asker:
    def __init__(self, answer):
        self.answer = answer
        self.spans = []

    def __call__(self, span):
        self.spans.append(span)
        return self.answer


def _idle_then_return(cfg, store, probe, clock, ask, minutes):
    from deskmate.recorder import Recorder

    recorder = Recorder(cfg, store, probe, clock, ask=ask)
    run_ticks(recorder, clock, 1)
    for i in range(1, minutes * 12 + 1):
        probe.idle = i * 5.0
        run_ticks(recorder, clock, 1)
    probe.idle = 0.0
    run_ticks(recorder, clock, 1)
    return recorder


def _idle_rows(rows):
    return [r for r in rows if r.reason != "input"]


@pytest.mark.parametrize("answer, presence", [(True, "reading"), (False, "away")])
def test_asks_once_and_applies_answer(cfg, store, probe, clock, answer, presence):
    ask = Asker(answer)
    expected = (presence, "user_confirmed")

    def applied():
        rows = _idle_rows(all_records(store))
        return bool(rows) and all((r.presence, r.reason) == expected for r in rows)

    recorder = _idle_then_return(cfg, store, probe, clock, ask, minutes=70)

    assert wait_until(lambda: len(ask.spans) == 1)
    run_ticks(recorder, clock, 1)
    assert wait_until(applied), "구간 전체가 답대로 바뀌지 않음"

    # 구간의 시작과 끝이 전달된다 (경계 틱 하나 정도의 차이는 허용)
    span, idle = ask.spans[0], _idle_rows(all_records(store))
    assert abs((span.start - idle[0].ts).total_seconds()) <= 5
    assert abs((span.end - idle[-1].ts).total_seconds()) <= 5

    # 같은 구간은 다시 묻지 않는다
    run_ticks(recorder, clock, 5)
    time.sleep(0.2)
    assert len(ask.spans) == 1


def test_59_minutes_does_not_ask(cfg, store, probe, clock):
    ask = Asker(True)
    _idle_then_return(cfg, store, probe, clock, ask, minutes=59)
    time.sleep(0.2)
    assert ask.spans == []
    assert all(r.reason != "user_confirmed" for r in all_records(store))


@pytest.mark.parametrize("answer", [True, False])
def test_answer_does_not_change_excluded_row(data_dir, store, probe, clock, answer):
    """46-G: 구간 안의 "기록 제외" 행은 "공부했나요?" 답이 바꾸지 않는다."""
    from deskmate.idle_review import review_return
    from deskmate.models import IdleSpan
    from deskmate.recorder import Recorder

    cfg = make_config(data_dir, exclude_words=("SecretApp", "비밀일기"))
    recorder = Recorder(cfg, store, probe, clock)
    probe.idle = 600.0
    run_ticks(recorder, clock, 1)
    probe.title = "비밀일기를 쓰자"
    run_ticks(recorder, clock, 1)
    probe.title = "메모 - 메모장"
    run_ticks(recorder, clock, 1)

    before = all_records(store)
    review_return(store, IdleSpan(before[0].ts, before[-1].ts), answer)
    after = all_records(store)

    assert after[1] == before[1]
    assert (after[1].presence, after[1].reason) == ("excluded", "excluded")
    assert {after[0].reason, after[2].reason} == {"user_confirmed"}


# 3단계 — 16-B
@pytest.mark.parametrize("answer, category", [(True, "study"), (False, "away")])
def test_answer_also_changes_activity(cfg, store, probe, clock, answer, category):
    from datetime import timedelta

    from conftest import T0
    from deskmate.idle_review import review_return
    from deskmate.models import IdleSpan
    from deskmate.recorder import Recorder

    probe.idle = 600.0
    run_ticks(Recorder(cfg, store, probe, clock), clock, 5)
    end = T0 + timedelta(seconds=20)

    review_return(store, IdleSpan(T0, end), answer)

    assert [r.category for r in store.activity_between(T0, end)] == [category] * 5
