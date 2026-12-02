""""시작" 기록만으로 43번의 "작업 환경 열기" 수치를 계산한다."""
from dataclasses import dataclass
from datetime import timedelta

from .store import from_text

WINDOW = timedelta(minutes=10)
FAST_CLOSE = timedelta(minutes=1)
BROWSERS = {"chrome.exe", "msedge.exe", "whale.exe", "firefox.exe"}


@dataclass(frozen=True)
class Metrics:
    added: frozenset  # 10분 안에 직접 더 연 항목
    closed_fast: frozenset  # 우리가 열었는데 1분 안에 닫음
    redo_missed: frozenset  # "다시 열기" 방식이 빠뜨렸을 것
    redo_unneeded: frozenset
    ours_unneeded: frozenset
    incomplete: bool


def measure(store, launch_id) -> Metrics:
    launch = next(r for r in store.launches() if r["id"] == launch_id)
    began = from_text(launch["ts"])
    end = began + WINDOW

    sets = {"ours": set(), "already_open": set(), "all_previous": set()}
    companions = set()
    for row in store.launch_items(launch_id):
        item = (row["kind"], row["item"])
        if row["set"] == "ours":
            if row["result"] != "ok":
                continue  # 실패한 것은 사용자가 열면 "직접 연 것"이다
            if row["kind"] == "program":
                companions.add(item)
        elif row["result"] == "companion":
            companions.add(item)
        sets[row["set"]].add(item)
    ours, previous = sets["ours"], sets["all_previous"]

    spans = {}
    for span in store.spans_between(began, end):
        item = (("file", span["file_name"]) if span["file_name"] else ("program", span["app"]))
        spans.setdefault(item, []).append(span)
    seen = {item for item, rows in spans.items()
            if any(from_text(s["first_ts"]) >= began for s in rows)}
    added = seen - ours - sets["already_open"]
    if any(kind == "url" for kind, _ in ours):  # 우리가 연 주소 때문에 뜬 브라우저
        added -= {("program", app) for app in BROWSERS}

    closed_fast = set()
    for item in ours:
        early = [s for s in spans.get(item, ())
                 if from_text(s["first_ts"]) < began + FAST_CLOSE]
        if early:
            latest = max(early, key=lambda s: s["last_ts"])
            if latest["closed"] and from_text(latest["last_ts"]) < began + FAST_CLOSE:
                closed_fast.add(item)

    apps = {r.ts: r.app.lower() for r in store.records_between(began, end)}
    front = {("file", a.file) if a.file else ("program", apps.get(a.ts, ""))
             for a in store.activity_between(began, end)}

    def unneeded(items):
        return frozenset(i for i in items - front - companions if i[0] != "url")

    incomplete = any(e.kind in ("pause", "stop") for e in store.events_between(began, end))
    return Metrics(frozenset(added), frozenset(closed_fast), frozenset(added - previous),
                   unneeded(previous), unneeded(ours), incomplete)
