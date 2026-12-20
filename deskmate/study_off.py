"""공부 모드를 알아서 끄고 알린다 (PLAN.md ⑭). 상태는 state 테이블에 둔다."""
import json
from datetime import timedelta

from . import control
from .classify import REST, program_kind
from .privacy import has_excluded_word
from .store import from_text, observed, to_text

IDLE_SEC = 30 * 60
REST_SEC = 10 * 60
BREAK_SEC = 120  # 기록이 이만큼 끊겼다 이어지면 꺼졌거나 잠든 것
SHOW = timedelta(minutes=10)  # 처음 입력부터 보이는 시간
MESSAGE = "공부 모드 껐음 [다시 켜기]"
OBSERVED = observed(study="off")


def _state(store) -> dict:
    return json.loads(store.get_state("study_off") or "{}")


def _save(store, value):
    store.set_state("study_off", json.dumps(value, ensure_ascii=False) if value else "")


class Watch:
    """기록기가 틱마다 check 를 부른다. 끌 까닭이 있으면 그 문구."""

    def __init__(self, store, cfg):
        self.store, self.cfg = store, cfg
        self._rest_since = None

    def check(self, sample, last) -> str | None:
        """last: 이 틱 앞의 마지막 기록 시각 (없으면 None)."""
        now = sample.ts
        if (last and (now - last).total_seconds() > max(BREAK_SEC, 3 * self.cfg.interval_sec)
                and not any(e.kind in ("pause", "resume") and e.ts > last
                            for e in self.store.events_between(last, now))):
            return "컴퓨터가 꺼졌거나 잠들었다 켜짐"
        day = self.store.get_state("hand_study_day")
        if not day:
            self.store.set_state("hand_study_day", str(now.date()))
        elif day != str(now.date()):
            return "날짜가 바뀜"
        if sample.idle_seconds >= IDLE_SEC:
            return "입력 없이 30분이 지남"
        if sample.app:  # 창이 안 읽히는 틱은 이어진 것으로 둔다
            resting = (program_kind(sample.app, self.cfg) == REST or any(
                has_excluded_word(text, self.cfg.rest_words)
                for text in (sample.app, sample.title)))
            self._rest_since = (self._rest_since or now) if resting else None
        if self._rest_since and (now - self._rest_since).total_seconds() >= REST_SEC:
            return "휴식 앱을 10분 넘게 씀"
        return None

    def reset(self):
        self._rest_since = None


def off(store, now, why):
    control.set_hand_study(store, False)
    _save(store, {"ts": to_text(now), "seen": None, "announced": False})
    store.add_decision(now, OBSERVED, "study_off", f"공부 모드를 끔: {why}", None)


def restore(store, now):
    """[다시 켜기], 또는 켜기 명령."""
    if _state(store):
        store.add_decision(now, OBSERVED, "study_off", "공부 모드를 다시 켬", None)
    control.set_hand_study(store, True)


def seen(store, now):
    """끈 뒤 처음 입력. 여기서부터 10분을 센다."""
    found = _state(store)
    if found and not found["seen"]:
        _save(store, {**found, "seen": to_text(now)})


def notice(store, now) -> dict:
    """아직 보여줄 것. 없으면 {}."""
    found = _state(store)
    if not found or (found["seen"] and now - from_text(found["seen"]) >= SHOW):
        return {}
    return found


def fresh(store, now) -> bool:
    """방금(30초 안): 창 상태와 관계없이 미니 아이콘을 띄운다."""
    found = notice(store, now)
    return bool(found) and now - from_text(found["seen"] or found["ts"]) < timedelta(seconds=30)


def line(store, now) -> str:
    return MESSAGE if notice(store, now) else ""


def unannounced(store) -> str | None:
    with store.locked():
        found = _state(store)
        if not found or found["announced"]:
            return None
        _save(store, {**found, "announced": True})
    return MESSAGE
