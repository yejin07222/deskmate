"""작업 환경에서 항목 빼기: 직접 뺀 것과, 바로 닫은 것을 알아서 빼기 (PLAN.md ②)."""
from . import launch_metrics
from .store import from_text, observed

AUTO_KINDS = ("file", "program")  # 웹 탭은 1분 규칙이 이미 있고, LMS 페이지는 직접만
RECENT, CLOSED = 3, 2  # 최근 3번 중 2번
UNDO_SEC = 10  # 직접 뺀 것의 ↺가 남는 시간


def removed(store, key) -> set:
    """지금 빠져 있는 (종류, 값)."""
    return {(r["kind"], r["item"]) for r in store.env_removed(key) if r["restored_ts"] is None}


def _starts(store, key) -> list[dict]:
    """버튼으로 연 "시작" (목록, 알림). 이어하기, MCP, 저절로 연 것은 뺀다."""
    automatic = {s["launch_id"] for s in store.suggestions() if s["action"] == "open"}
    return [r for r in store.launches() if r["todo_key"] == key
            and r["source"] in ("start", "suggestion", "routine") and r["id"] not in automatic]


def update(store, key, now):
    """최근에 연 3번 중 2번을 1분 안에 닫은 파일과 프로그램을 뺀다."""
    with store.locked():
        restored = {(r["kind"], r["item"]): from_text(r["restored_ts"])
                    for r in store.env_removed(key) if r["restored_ts"]}
        gone = removed(store, key)
        opened = {}  # 항목 -> 연 "시작" 번호 (오래된 것부터)
        for launch in _starts(store, key):
            began = from_text(launch["ts"])
            if now - began < launch_metrics.FAST_CLOSE:
                continue  # 아직 닫았는지 알 수 없다
            for row in store.launch_items(launch["id"]):
                item = (row["kind"], row["item"])
                if (row["set"] == "ours" and row["result"] == "ok" and row["kind"] in AUTO_KINDS
                        and item not in gone
                        and (item not in restored or began > restored[item])):
                    opened.setdefault(item, []).append(launch["id"])
        measured = {}
        for item, numbers in opened.items():
            if len(numbers) < CLOSED:
                continue
            count, seen = 0, 0
            for number in reversed(numbers):
                if number not in measured:
                    measured[number] = launch_metrics.measure(store, number)
                if measured[number].incomplete:
                    continue
                seen += 1
                count += item in measured[number].closed_fast
                if seen == RECENT:
                    break
            if count >= CLOSED:
                store.add_env_removed(key, *item, "auto", now)
                store.add_decision(now, observed(todo=key, kind=item[0], item=item[1]),
                                   "auto_remove", f"최근 {RECENT}번 중 {CLOSED}번 1분 안에 닫음", None)


def chips(store, key, now) -> list[tuple]:
    """↺로 보일 (종류, 값, how). 자동은 다음 "시작"까지, 직접은 잠깐."""
    starts = [from_text(r["ts"]) for r in _starts(store, key)]
    shown = []
    for row in store.env_removed(key):
        if row["restored_ts"]:
            continue
        since = from_text(row["removed_ts"])
        visible = (not any(ts > since for ts in starts) if row["how"] == "auto"
                   else (now - since).total_seconds() <= UNDO_SEC)
        if visible:
            shown.append((row["kind"], row["item"], row["how"]))
    return shown
