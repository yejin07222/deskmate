"""고친 규칙으로 지난 틱을 다시 판단한다. 계산만 하고 저장한 기록은 바꾸지 않는다.

당시의 LLM 답, 내 답, 앞뒤로 정한 결과는 새 규칙에 걸리지 않으면 그대로 둔다.
"""
from datetime import timedelta

from . import clue, labels
from .classify import FLOW, STUDY, TASK, classify, context
from .models import AWAY
from .store import from_text

QUIET_REASONS = ("hand_study", "idle_study")


def _quiet(store, cfg, ts, reason) -> int:
    """그 틱까지 입력이 없었던 초. 같은 이유로 이어진 앞 틱으로 되짚는다."""
    gap = timedelta(seconds=3 * cfg.interval_sec)
    count, last = 0, ts
    for record in reversed(store.records_between(ts - timedelta(seconds=cfg.idle_away_sec), ts)):
        if record.ts >= ts:
            continue
        if record.reason != reason or last - record.ts > gap:
            break
        count, last = count + 1, record.ts
    return cfg.idle_threshold_sec + count * cfg.interval_sec


def predict(store, cfg, row) -> dict:
    """row: store.judged_all() 의 한 줄. {"rules": (분류, 할 일), "final": (분류, 할 일)}."""
    def pair(category, key):
        return category, key if category == TASK else None

    got = {"rules": pair(row["rules_category"], row["rules_todo_key"]),
           "final": pair(row["category"], row["todo_key"])}
    ts = from_text(row["ts"])
    # LLM 이 정했지만 단서가 없던 화면은 이제 LLM 에 맡기지 않으므로 규칙 결과로 센다.
    if row["source"] == "llm" and not clue.has_clue(
            store, row["title"], row["file"], labels.todos_at(store, ts)):
        got["final"] = got["rules"]
    if (row["reason"] in QUIET_REASONS
            and _quiet(store, cfg, ts, row["reason"]) >= cfg.idle_away_sec):
        return {"rules": (AWAY, None), "final": (AWAY, None)}
    if row["rules_rule"] in (7, 8):
        span = timedelta(seconds=cfg.idle_away_sec + cfg.idle_threshold_sec)
        flow, after_game = context(store.records_between(ts - max(span, FLOW), ts), cfg, ts)
        new = classify(row["app"], row["title"], row["presence"], [], cfg, flow=flow,
                       after_game=after_game)
        # 당시에 앞뒤나 AI 가 좁힌 할 일은 "공부"로 되돌리지 않는다.
        narrowed = new.category == STUDY and got["final"][0] == TASK
        if new.rule >= 9 and narrowed:
            return {"rules": (new.category, None), "final": got["final"]}
        if new.rule >= 9:
            return {"rules": (new.category, None), "final": (new.category, None)}
    return got
