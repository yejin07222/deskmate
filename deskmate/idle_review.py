"""1시간 넘는 입력 없음 구간을 찾아, 돌아왔을 때 답에 따라 기록을 고친다."""
from datetime import datetime

from .models import ACTIVE, AWAY, KST, OWN, READING, IdleSpan

# 공부 모드와 이미 확인한 구간은 묻지 않는다.
IDLE_REASONS = ("lock", "sleep", "idle_away", "idle_study")


def find_idle_span(store, now, cfg) -> IdleSpan | None:
    rows = store.latest_presence()
    latest = next(rows, None)
    if latest is None or latest[1] != ACTIVE:
        return None

    start = end = first_reason = None
    previous = latest[0]
    for ts, presence, reason in rows:
        # 돌아와서 DeskMate 화면부터 본 틱은 건너뛴다.
        if (start is None and reason == OWN and presence == ACTIVE
                and (previous - ts).total_seconds() <= 3 * cfg.interval_sec):
            previous = ts
            continue
        # 기록기가 꺼져 있던 공백 너머는 이어진 구간이 아니다.
        if reason not in IDLE_REASONS or (previous - ts).total_seconds() > 3 * cfg.interval_sec:
            break
        end = end or ts
        start = previous = ts
        first_reason = reason

    if start is None:
        return None
    # 마지막 입력부터 센다. 마지막 틱이 차지하는 시간도 포함한다.
    seconds = (end - start).total_seconds() + cfg.interval_sec
    # idle_* 행은 입력이 idle_threshold_sec 동안 없어야 시작한다.
    if first_reason in ("idle_away", "idle_study"):
        seconds += cfg.idle_threshold_sec
    if seconds <= cfg.long_idle_sec:
        return None
    if store.was_asked(start):
        return None
    return IdleSpan(start, end)


def review_return(store, span: IdleSpan, answer: bool | None) -> int:
    changed = 0
    if answer is not None:
        presence = READING if answer else AWAY
        changed = store.update_span(span.start, span.end, presence, "user_confirmed",
                                    only_reasons=IDLE_REASONS)
        store.confirm_activity(span.start, span.end, answer)
    store.add_idle_question(span.start, span.end, datetime.now(KST), answer)
    return changed
