"""저장된 기록만으로 합격 기준 4(반복 일)와 5(제안), 개입 검토 결과를 계산한다."""
from . import routine
from .classify import STUDY, TASK
from .coach import todo_key_of
from .decide import PENDING
from .store import from_text

DONE_SEC = 60
MIN_ROUTINES = 5
MIN_SUGGESTIONS = 20
EDGE = 10  # 앞뒤로 비교하는 수


def routine_accuracy(store) -> dict:
    """답한 후보 중 "맞다" 비율."""
    answers = [r["answer"] for r in store.routines() if r["answer"] is not None]
    yes = sum(answers)
    return {"answered": len(answers), "yes": yes, "enough": len(answers) >= MIN_ROUTINES,
            "ratio": yes / len(answers) if answers else None}


def suggestion_outcomes(store) -> dict:
    """전달되고 반응이 정해진 제안. "공부 중"(correct)은 거절에도 센다. 되묻기는 뺀다."""
    shown = [s for s in store.suggestions()
             if s["delivery"] == "sent" and s["reaction"] and s["kind"] != "classify"]
    reactions = [s["reaction"] for s in shown if not s["cancelled"]]  # 수락 후 취소는 뺀다
    counts = {name: reactions.count(name)
              for name in ("accept", "later", "ignore", "refuse", "correct")}
    counts["refuse"] += counts["correct"]
    enough = len(reactions) >= MIN_SUGGESTIONS

    def bad_ratio(part):
        bad = sum(r in ("ignore", "refuse", "correct") for r in part)
        return bad / len(part) if part else None

    first, last = bad_ratio(reactions[:EDGE]), bad_ratio(reactions[-EDGE:])
    return {"total": len(reactions), **counts, "cancelled": len(shown) - len(reactions),
            "enough": enough,
            "passed": enough and counts["accept"] * 2 >= len(reactions) and last < first,
            "first10": first, "last10": last}


def _did(store, row, interval_sec) -> bool:
    """검토 뒤 15분 안에 그 일을 1분 이상 했는지. 보낸 것과 막은 것에 같은 잣대."""
    start = from_text(row["ts"])
    end = start + PENDING
    activities = store.activity_between(start, end)
    key = todo_key_of(store, row["kind"], row["target"])
    if row["kind"] == "rest":
        ticks = sum(a.category in (TASK, STUDY) for a in activities)
    elif key:
        ticks = sum(a.todo_key == key for a in activities)
    else:  # 할 일이 아닌 반복 일
        found = next((r for r in store.routines()
                      if f"routine:{r['id']}" == row["target"]), None)
        ticks = sum(
            found is not None and (found["kind"], found["value"]) in {
                ("program", r["app"].lower()), ("file", r["file"]),
                ("site", routine.site_name(r["app"], r["title"]))}
            for r in store.usage_between(start, end))
    return ticks * interval_sec >= DONE_SEC


def review_outcomes(store, interval_sec=5) -> dict:
    """막은 수와 보낸 수, 각각 실제로 한 비율. 마감 위험은 세지 않는다."""
    result = {}
    for name, value in (("blocked", 0), ("sent", 1)):
        rows = [r for r in store.reviews() if r["kind"] != "risk" and r["llm_send"] == value
                # 보내기로 했지만 직전 확인에 걸린 것은 보낸 것이 아니다.
                and not (value and r["suggestion_id"] is None)]
        done = sum(_did(store, r, interval_sec) for r in rows)
        result[name] = len(rows)
        result[f"{name}_done"] = done / len(rows) if rows else None
    return result
