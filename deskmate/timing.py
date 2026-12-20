"""제안을 건넬 틈 (PLAN.md ⑯). 모아 둔 제안은 state "waiting_suggestion" 에 하나."""
import json
from datetime import timedelta

from .models import ACTIVE, AWAY, OWN
from .store import from_text

WAIT = timedelta(minutes=30)
LEFT_REST_SEC = 30  # 휴식에서 다른 것이 이만큼 이어지면 넘어간 것
HELD_KINDS = ("next", "rest", "routine")


def load(store) -> dict:
    return json.loads(store.get_state("waiting_suggestion") or "{}")


def save(store, value):
    store.set_state("waiting_suggestion",
                    json.dumps(value, ensure_ascii=False) if value else "")


def moment(store, cfg, since, now) -> str | None:
    """since 뒤에 생긴 틈. "…때"."""
    finished = store.get_state("finished_ts")
    if finished and since < from_text(finished) <= now:
        return "끝내기를 눌렀을 때"
    count = LEFT_REST_SEC // cfg.interval_sec
    recent = store.records_between(since - timedelta(seconds=LEFT_REST_SEC + 60), now)
    categories = {a.ts: a.category for a in store.activity_between(
        since - timedelta(seconds=LEFT_REST_SEC + 60), now)}
    for before, record in zip(recent, recent[1:]):
        if record.ts <= since:
            continue
        if record.presence == ACTIVE and before.presence == AWAY:
            return "자리에서 돌아왔을 때"
        if record.reason == OWN and before.reason != OWN:
            return "DeskMate 창을 열었을 때"
    # 마지막 count 틱이 모두 휴식이 아니고 그 앞이 휴식
    tail = [categories.get(r.ts) for r in recent[-(count + 1):]]
    if (len(tail) == count + 1 and tail[0] == "rest"
            and all(c not in (None, "rest", AWAY) for c in tail[1:])):
        return "휴식에서 넘어갔을 때"
    return None
