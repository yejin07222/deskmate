"""이번 주에 배운 것 (PLAN.md ⑤-2). 이미 있는 기록을 세기만 한다."""
from datetime import timedelta

from . import decide
from .store import from_text

DAYS = 7
_LEVEL = {decide.LESS: "덜", decide.BASE: "그대로", decide.MORE: "더"}


def lines(store, cfg, now) -> list[str]:
    since = now - timedelta(days=DAYS)
    found = []
    todos, items = store.new_environment(since)
    if items:
        found.append(f"새로 배운 작업 환경: 할 일 {todos}개 · 창 {items}개")
    routines = store.routines()
    seen = sum(from_text(r["found_ts"]) >= since for r in routines)
    sure = sum(r["answer"] == 1 and r["answered_ts"] and from_text(r["answered_ts"]) >= since
               for r in routines)
    if seen or sure:
        found.append(f"반복 일: 찾음 {seen} · 확인 {sure}")
    answered = [s for s in store.suggestions() if s["delivery"] == "sent" and s["reaction"]
                and s["reaction"] not in ("later", "cancelled") and from_text(s["ts"]) >= since]
    if answered:
        accepted = sum(s["reaction"] == "accept" for s in answered)
        recent = answered[-5:]
        ratio = sum(s["reaction"] == "accept" for s in recent) / len(recent)
        level = (decide.BASE if len(recent) < 3 else decide.LESS if ratio <= 0.2
                 else decide.MORE if ratio >= 0.6 else decide.BASE)
        found.append(f"제안 수락 {accepted}/{len(answered)} "
                     f"({round(100 * accepted / len(answered))}%) · 관리 정도 {_LEVEL[level]}")
    inherited = store.similar_answered_since(since)
    if inherited:
        found.append(f"비슷한 이름 물려받기: {inherited}")
    return found


def banner(store, cfg, now) -> list[str]:
    """월요일 처음 열 때 위 칸에 보일 줄. 닫았거나 그날이 아니면 비어 있다."""
    if now.weekday() != 0 or store.get_state("weekly_closed") == str(now.date()):
        return []
    return lines(store, cfg, now)


def close(store, now):
    store.set_state("weekly_closed", str(now.date()))
