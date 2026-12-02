"""자리 비움 / 읽기·손공부 판단. 소리는 보지 않는다."""
from .models import ACTIVE, AWAY, READING
from .study import is_study_material


def decide_presence(sample, cfg, hand_study: bool) -> tuple[str, str]:
    if not sample.locked and sample.idle_seconds < cfg.idle_threshold_sec:
        return ACTIVE, "input"
    if hand_study:
        return READING, "hand_study"
    if sample.locked:
        return AWAY, "lock"
    if is_study_material(sample.app, sample.title, cfg):
        return READING, "idle_study"
    return AWAY, "idle_away"
