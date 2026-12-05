""""시작" 기록만으로 합격 기준 2(작업 환경)와 3(이어하기)의 수치를 계산한다."""
from dataclasses import dataclass
from datetime import timedelta

from . import environment
from .history import canonical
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
    web_unresolved: int = 0  # 10분 안의 탭 중 주소를 못 찾은 수 (incomplete 와 별개)


def _seconds_within(row, began, end) -> float:
    """탭 구간 중 began~end 에 앞에 있던 시간. 틱 하나의 길이를 더한다."""
    first, last = from_text(row["first_ts"]), from_text(row["last_ts"])
    step = (last - first).total_seconds() / (row["ticks"] - 1) if row["ticks"] > 1 else 5
    return max(0.0, (min(last, end) - max(first, began)).total_seconds()) + step


def _closed_early(rows, began) -> bool:
    """began 부터 1분 안에 보인 창 구간이 있고, 모두 1분 안에 닫혔다."""
    seen = [s for s in rows if from_text(s["first_ts"]) < began + FAST_CLOSE]
    return bool(seen) and len(seen) == len(rows) and all(
        s["closed"] and from_text(s["last_ts"]) < began + FAST_CLOSE for s in seen)


def fronted(store, launch_id) -> set:
    """열고 10분 안에 맨 앞에 둔 (종류, 값)."""
    launch = next(r for r in store.launches() if r["id"] == launch_id)
    began = from_text(launch["ts"])
    web_front = _watched_tabs(store, launch["todo_key"], began)[1]
    return _front(store, began, began + WINDOW, web_front)


def _watched_tabs(store, todo_key, began):
    """10분 동안의 (주소별 앞에 있던 초, 앞에 온 주소, 주소를 못 찾은 탭)."""
    end = began + WINDOW
    watched, web_front, unresolved = {}, set(), set()
    for row in store.web_tabs(todo_key):
        if not (from_text(row["first_ts"]) <= end and from_text(row["last_ts"]) >= began):
            continue
        if row["url"] is None:
            unresolved.add((row["app"], row["title"]))
            continue
        item = ("web", canonical(row["url"]))
        if row["kind"] == "front":
            web_front.add(item)
            watched[item] = watched.get(item, 0) + _seconds_within(row, began, end)
    return watched, web_front, unresolved


def _front(store, began, end, web_front) -> set:
    apps = {r.ts: r.app.lower() for r in store.records_between(began, end)}
    return {("file", a.file) if a.file else ("program", apps.get(a.ts, ""))
            for a in store.activity_between(began, end)} | web_front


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
    tabs = store.web_tabs(launch["todo_key"])
    watched, web_front, unresolved = _watched_tabs(store, launch["todo_key"], began)
    seen |= {item for item, seconds in watched.items()
             if seconds >= environment.TAB_MIN_SEC}
    # "시작"과 같은 초의 틱은 새 구간이 되므로 그 직전까지를 본다.
    before = began - timedelta(seconds=1)
    env = environment.build(store, launch["todo_key"], before)
    if env.sound_url:
        companions.add(("web", env.sound_url))
    # 주소 때문에 따로 켜지 않은 작업 동반 브라우저는 기록에 없어도 작업 동반이다.
    companions |= {("program", app) for app, _ in env.programs
                   if app in BROWSERS and app not in env.used}
    # 쓰기만 한 프로그램은 우리가 열었어도 작업 동반이 아니라 쓰였는지로 본다.
    companions -= {("program", app) for app in env.used}

    added = seen - ours - sets["already_open"]
    if any(kind in ("url", "web") for kind, _ in ours):  # 우리가 연 주소 때문에 뜬 브라우저
        added -= {("program", app) for app in BROWSERS}

    closed_fast = set()
    apps_of = {("web", canonical(r["url"])): r["app"] for r in tabs if r["url"]}
    for item in ours:
        if item[0] == "web":  # 탭 닫힘은 알 수 없어 그 브라우저의 창으로 본다
            windows = [s for rows in spans.values() for s in rows
                       if s["app"] == apps_of.get(item)]
            if _closed_early(windows, began):
                closed_fast.add(item)
            continue
        early = [s for s in spans.get(item, ())
                 if from_text(s["first_ts"]) < began + FAST_CLOSE]
        if early:
            latest = max(early, key=lambda s: s["last_ts"])
            if latest["closed"] and from_text(latest["last_ts"]) < began + FAST_CLOSE:
                closed_fast.add(item)

    front = _front(store, began, end, web_front)

    def unneeded(items):
        return frozenset(i for i in items - front - companions if i[0] != "url")

    incomplete = any(e.kind in ("pause", "stop") for e in store.events_between(began, end))
    return Metrics(frozenset(added), frozenset(closed_fast), frozenset(added - previous),
                   unneeded(previous), unneeded(ours), incomplete, len(unresolved))
