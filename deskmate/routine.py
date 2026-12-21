"""반복 일 찾기 (요구사항 47): 매일, 평일, 요일 단위로 비슷한 시각에 한 일."""
from collections import defaultdict
from datetime import timedelta
from statistics import median

from .history import page_title
from .models import AWAY, EXCLUDED
from .privacy import WEB_BROWSERS, has_excluded_word
from .store import from_text, to_text
from .todos import list_todos
from .windows import segments

SHELL_APPS = ("", "explorer.exe")
GAP_SEC = 600  # 끊김이 이 이하면 같은 한 번
MIN_SEC = 600  # 합쳐서 이 이상이어야 한 번
NEAR_MIN = 30  # 시작 시각 차이
DAY = 24 * 60
WEEKLY_DAYS, DAILY_DAYS = 28, 14


def site_name(app, title) -> str | None:
    """브라우저 창 제목 끝의 사이트 이름."""
    if app.lower() not in WEB_BROWSERS or not title:
        return None
    parts = segments(page_title(title))
    return parts[-1] if len(parts) > 1 and parts[-1] else None


def target_of(app, title, todo_key, file) -> tuple[str, str]:
    if todo_key:
        return "todo", todo_key
    if file:
        return "file", file
    site = site_name(app, title)
    return ("site", site) if site else ("program", app.lower())


def difference(a, b) -> int:
    """하루 안의 두 시각(분) 차이. 자정을 넘겨 잰다."""
    d = abs(a - b) % DAY
    return min(d, DAY - d)


def _occurrences(store, cfg, now) -> dict:
    """{대상: [(시작 시각, 길이 분)]}"""
    found = defaultdict(list)
    open_runs = {}  # 대상: [시작, 마지막, 틱 수]

    def close(target):
        start, _, ticks = open_runs.pop(target)
        if ticks * cfg.interval_sec >= MIN_SEC:
            found[target].append((start, ticks * cfg.interval_sec // 60))

    for row in store.usage_between(now - timedelta(days=WEEKLY_DAYS + 1), now):
        if (row["presence"] in (AWAY, EXCLUDED) or row["category"] == AWAY
                or row["app"].lower() in SHELL_APPS):
            continue
        target = target_of(row["app"], row["title"], row["todo_key"], row["file"])
        ts = from_text(row["ts"])
        run = open_runs.get(target)
        if run and (ts - run[1]).total_seconds() - cfg.interval_sec > GAP_SEC:
            close(target)
            run = None
        if run:
            run[1], run[2] = ts, run[2] + 1
        else:
            open_runs[target] = [ts, ts, 1]
    for target in list(open_runs):
        close(target)
    return found


def _clusters(items):
    """items: (날짜, 분, 길이). 시작 시각이 30분 안에 드는 것끼리, 날이 많은 묶음부터."""
    items = list(items)
    while items:
        best = max(
            ([i for i in items if (i[1] - anchor[1]) % DAY <= NEAR_MIN] for anchor in items),
            key=lambda group: (len({i[0] for i in group}), len(group)))
        yield best
        items = [i for i in items if i not in best]


def _summary(group, unit, weekday=None) -> dict:
    anchor = min((i[1] for i in group),
                 key=lambda a: max((i[1] - a) % DAY for i in group))
    return {"unit": unit, "weekday": weekday,
            "minute": int(anchor + median((i[1] - anchor) % DAY for i in group)) % DAY,
            "duration_min": int(median(i[2] for i in group)),
            "days": len({i[0] for i in group})}


def _candidates(occurrences, today):
    recent = [(s.date(), s.hour * 60 + s.minute, length) for s, length in occurrences
              if (today - s.date()).days <= WEEKLY_DAYS]
    for group in _clusters(recent):
        short = [i for i in group if (today - i[0]).days <= DAILY_DAYS]
        days = {i[0] for i in short}
        weekdays = [i for i in short if i[0].weekday() < 5]
        work_days = {i[0] for i in weekdays}
        if len(days) >= 3 and any(d.weekday() >= 5 for d in days):
            yield _summary(short, "daily")
        elif len(work_days) >= 3 and len({d.weekday() for d in work_days}) >= 2:
            yield _summary(weekdays, "weekdays")
        else:
            for weekday in range(7):
                same = [i for i in group if i[0].weekday() == weekday]
                if len({i[0] for i in same}) >= 2:
                    yield _summary(same, "weekly", weekday)


def label(store, kind, value) -> str:
    """화면과 알림에 보일 이름."""
    if kind != "todo":
        return value
    return next((t.title for t in list_todos(store, include_done=True) if t.key == value), value)


def allowed(store, cfg, row) -> bool:
    """제외 단어에 걸리지 않고, 삭제한 할 일이 아닌지."""
    if row["kind"] == "todo" and row["value"] in store.hidden_todos():
        return False
    return not any(has_excluded_word(text, cfg.exclude_words)
                   for text in (row["value"], label(store, row["kind"], row["value"])))


def update(store, cfg, now):
    """후보를 다시 계산한다. 같은 후보는 갱신하고, "아니다"라고 한 것은 다시 만들지 않는다."""
    with store.locked():
        for (kind, value), occurrences in _occurrences(store, cfg, now).items():
            if not allowed(store, cfg, {"kind": kind, "value": value}):
                continue
            for found in _candidates(occurrences, now.date()):
                same = next((r for r in store.routines()
                             if (r["kind"], r["value"], r["unit"], r["weekday"])
                             == (kind, value, found["unit"], found["weekday"])
                             and difference(r["minute"], found["minute"]) <= NEAR_MIN), None)
                if same is None:
                    store.add_routine({**found, "kind": kind, "value": value,
                                       "found_ts": to_text(now), "active": 1})
                elif same["answer"] != 0:
                    store.update_routine(same["id"], {
                        k: found[k] for k in ("minute", "duration_min", "days")})


def answer(store, number, yes, now):
    store.update_routine(number, {"answer": int(yes), "answered_ts": to_text(now)})


def stop(store, number, now):
    """"그만 챙기기". 처음 답은 남긴다."""
    store.update_routine(number, {"active": 0})
