"""저장된 기록만으로 합격 기준 4(반복 일)와 5(제안 수락)를 계산한다."""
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
    reactions = [s["reaction"] for s in store.suggestions()
                 if s["delivery"] == "sent" and s["reaction"] and s["kind"] != "classify"]
    counts = {name: reactions.count(name)
              for name in ("accept", "later", "ignore", "refuse", "correct")}
    counts["refuse"] += counts["correct"]
    enough = len(reactions) >= MIN_SUGGESTIONS

    def bad_ratio(part):
        bad = sum(r in ("ignore", "refuse", "correct") for r in part)
        return bad / len(part) if part else None

    return {"total": len(reactions), **counts, "enough": enough,
            "passed": enough and counts["accept"] * 2 >= len(reactions),
            "first10": bad_ratio(reactions[:EDGE]), "last10": bad_ratio(reactions[-EDGE:])}
