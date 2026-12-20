"""자동으로 켠 것의 "○○ 켰음 · [취소]"와 취소 (PLAN.md ⑪-1). 상태는 state 테이블에 둔다."""
from . import session
from .store import from_text, observed, to_text

SUFFIX = " 켰음 · [취소]"
SHOW_SEC = 30  # 미니 아이콘에 보이는 시간
LINE_MAX = 24


def message(name) -> str:
    return name + SUFFIX


def post(store, now, name, target, key=None, since=None, suggestion=None):
    """방금 켠 것. key 가 있으면 타이머도 켠 것."""
    session.set_notice(store, {"name": name, "target": target, "key": key, "since": since,
                               "suggestion": suggestion, "ts": to_text(now), "announced": True})


def unannounced(store) -> str | None:
    """아직 알리지 않은 것의 문구. 한 번만 준다."""
    with store.locked():
        found = session.notice(store)
        if not found or found["announced"]:
            return None
        session.set_notice(store, {**found, "announced": True})
    return message(found["name"])


def _live(store, now, limit) -> dict:
    """limit 초 안이고, 타이머를 켠 것이면 아직 그 일을 하는 중인 표시."""
    found = session.notice(store)
    if not found or not 0 <= (now - from_text(found["ts"])).total_seconds() < limit:
        return {}
    if found["key"] and (session.current(store) != found["key"]
                         or store.get_state("session_since") != found["since"]):
        return {}
    return found


def line(store, now) -> str:
    found = _live(store, now, SHOW_SEC)
    if not found:
        return ""
    name, room = found["name"], LINE_MAX - len(SUFFIX)
    return message(name if len(name) <= room else name[:room - 1] + "…")


def cancel(store, now, interval_sec) -> bool:
    """자동으로 켠 것을 없던 일로. 연 창은 그대로 둔다."""
    with store.locked():
        found = _live(store, now, session.CANCEL_SEC)
        if not found:
            return False
        if found["key"]:
            return session.cancel(store, now, interval_sec)
        if found.get("suggestion"):
            session.drop_suggestion(store, found["suggestion"], now)
        session.set_notice(store, None)
        store.add_decision(now, observed(target=found["target"]), "cancel_start",
                           f"자동으로 켠 것 취소: {found['target']}", None)
    return True
