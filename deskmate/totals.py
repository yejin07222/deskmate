"""할 일별 누적 시간 (요구사항 54). activity 에서 할 일로 분류된 틱만 센다."""
from datetime import timedelta

NONE = (0, 0, 0)  # (오늘, 이번 주, 총) 초


def by_task(store, cfg, now) -> dict[str, tuple[int, int, int]]:
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    monday = today - timedelta(days=today.weekday())
    return {key: tuple(n * cfg.interval_sec for n in counts)
            for key, *counts in store.task_tick_counts(today, monday)}


def duration(seconds) -> str:
    hours, minutes = divmod(int(seconds) // 60, 60)
    if not hours:
        return f"{minutes}분"
    return f"{hours}시간 {minutes}분" if minutes else f"{hours}시간"
