"""목표 시간이 있는 일의 오늘 추천 시간 (PLAN.md 7). 계산만 한다."""
import math

STEP_SEC = 1800
MAX_HOURS = 1000


def recommend(goal_sec, before_sec, due, now) -> int | None:
    """(목표 - 어제까지 누적) / 남은 날, 30분 단위 올림. 추천할 것이 없으면 None."""
    remaining = goal_sec - before_sec
    if due is None or due.date() < now.date() or remaining <= 0:
        return None
    days = (due.date() - now.date()).days + 1
    return math.ceil(remaining / days / STEP_SEC) * STEP_SEC


def parse_minutes(text) -> int | None:
    """입력한 시간(시)을 분으로. 비우면 None, 잘못되면 ValueError."""
    if not text.strip():
        return None
    hours = float(text)
    if not 0 < hours <= MAX_HOURS or round(hours * 60) < 1:  # nan 도 여기서 걸린다
        raise ValueError(text)
    return round(hours * 60)
