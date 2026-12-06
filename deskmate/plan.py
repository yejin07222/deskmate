"""오늘 계획 (PLAN.md ⑤-1). 규칙으로만 만든다. 저장소는 읽기만 한다."""
import json
import math
from datetime import timedelta

from . import decide, goal, routine, totals
from .config import parse_span
from .store import from_text

GAP_MIN = 10  # 항목 사이
DEFAULT_MIN, MIN_BLOCK, MAX_MIN = 60, 30, 180
HORIZON_DAYS = 7  # 이 안에 마감이면 넣는다
MAX_ITEMS = 4
LOOKBACK_DAYS = 7
NEAR_MIN = 60  # "이 시간"으로 보는 앞뒤 폭


def _clock(minute) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def _round_up(minutes, step=5) -> int:
    return math.ceil(minutes / step) * step


def classes_ended(cfg, now) -> int:
    """오늘 이미 끝난 수업 수. 늘어나면 계획을 다시 만든다."""
    minute = now.hour * 60 + now.minute
    return sum(end <= minute for _, end in decide._classes(cfg, now))


def _free_spans(cfg, now, busy) -> list[list[int]]:
    spans = []
    start_from = _round_up(now.hour * 60 + now.minute)
    for text in cfg.work_hours:
        span = parse_span(text)
        if span is None:
            continue
        pieces = [[max(span[0], start_from), span[1]]]
        for b_start, b_end in sorted(busy):
            cut = []
            for s, e in pieces:
                if b_end <= s or b_start >= e:
                    cut.append([s, e])
                    continue
                if s < b_start:
                    cut.append([s, b_start])
                if b_end < e:
                    cut.append([b_end, e])
            pieces = cut
        spans += [p for p in pieces if p[0] < p[1]]
    return sorted(spans)


def _days_at_time(store, key, now, start) -> int:
    """지난 며칠 중 며칠이 이 시각 앞뒤에 이 일을 했는지."""
    ticks = [from_text(t) for t in store.task_ticks(key, now)]
    days = 0
    for back in range(1, LOOKBACK_DAYS + 1):
        day = now.date() - timedelta(days=back)
        centre = now.replace(year=day.year, month=day.month, day=day.day, hour=start // 60,
                             minute=start % 60, second=0)
        if any(abs((t - centre).total_seconds()) <= NEAR_MIN * 60 for t in ticks):
            days += 1
    return days


def _candidates(store, cfg, now, todos, spent):
    goals, found = store.goals(), []
    for todo in todos:
        if todo.done or todo.submitted or todo.kind != "task":
            continue
        today, _, total = spent.get(todo.key, totals.NONE)
        minutes = goals.get(todo.key)
        wanted = goal.recommend(minutes * 60, total - today, todo.due, now) if minutes else None
        near = todo.due is not None and (todo.due.date() - now.date()).days <= HORIZON_DAYS
        if todo.due is not None and todo.due.date() < now.date():
            near = False
        if wanted is not None:
            if today >= wanted:
                continue
            need = _round_up((wanted - today) // 60)
        elif near:
            need = DEFAULT_MIN
        else:
            continue
        found.append((todo, min(max(need, MIN_BLOCK), MAX_MIN), wanted))
    found.sort(key=lambda f: (f[0].due is None, f[0].due or now, f[0].key))
    return found[:MAX_ITEMS]


def build(store, cfg, now, todos) -> list[dict]:
    spent = totals.by_task(store, cfg, now)
    classes = [(s, e) for s, e in decide._classes(cfg, now)]
    fixed = []
    for row in store.routines():
        if (row["answer"] == 1 and row["active"] and decide._routine_day(row, now)
                and routine.allowed(store, cfg, row)):
            fixed.append(row)
    busy = classes + [(r["minute"], r["minute"] + max(r["duration_min"], 10)) for r in fixed]
    spans = _free_spans(cfg, now, busy)

    items = []
    for todo, need, wanted in _candidates(store, cfg, now, todos, spent):
        span = next((s for s in spans if s[1] - s[0] >= need), None) or next(
            (s for s in spans if s[1] - s[0] >= MIN_BLOCK), None)
        if span is None:
            continue
        start, minutes = span[0], min(need, span[1] - span[0])
        span[0] = start + minutes + GAP_MIN
        why = []
        if todo.due is not None:
            days = (todo.due.date() - now.date()).days
            why.append("마감 오늘" if days == 0 else f"마감 {days}일")
        if wanted is not None:
            why.append(f"오늘 추천 {totals.duration(wanted)}")
        past = _days_at_time(store, todo.key, now, start)
        if past:
            why.append(f"지난 {past}일 이 시간에 함")
        items.append({"start": start, "minutes": minutes, "kind": "todo", "key": todo.key,
                      "title": todo.title, "why": " · ".join(why),
                      "text": f"{_clock(start)} {todo.title} {totals.duration(minutes * 60)}"})
    for row in fixed:
        if row["minute"] + 1 <= now.hour * 60 + now.minute:
            continue
        name = routine.label(store, row["kind"], row["value"]).removesuffix(".exe")
        unit = {"daily": "매일", "weekdays": "평일"}.get(row["unit"], "매주")
        items.append({"start": row["minute"], "minutes": row["duration_min"], "kind": "fixed",
                      "key": f"routine:{row['id']}", "title": name,
                      "why": f"{unit} {_clock(row['minute'])} · 최근 {row['days']}일 함",
                      "text": f"{_clock(row['minute'])} {name}"})
    return sorted(items, key=lambda i: (i["start"], i["key"]))


# ---- 오늘의 계획 상태 (표 day_plans). 결정 기록에도 남긴다.
ALERT_WINDOW_MIN = decide.ROUTINE_WINDOW_MIN


def _note(store, now, action, reason):
    store.add_decision(now, json.dumps({"plan": str(now.date())}), action, reason, None)


def show(store, cfg, now, todos) -> dict | None:
    """위 칸에 보일 오늘 계획. 닫았거나 보일 것이 없으면 None."""
    day = str(now.date())
    saved = store.day_plan(day)
    if saved and saved["state"] == "closed":
        return None
    ended = classes_ended(cfg, now)
    if saved and (saved["state"] == "accepted" or saved["version"] == ended):
        return saved
    items = build(store, cfg, now, todos)
    if not items:
        return None
    return store.save_day_plan(day, ended, "shown", items)


def respond(store, now, action) -> bool:
    saved = store.day_plan(str(now.date()))
    if not saved or saved["state"] != "shown" or action not in ("accept", "close"):
        return False
    state = "accepted" if action == "accept" else "closed"
    store.save_day_plan(saved["day"], saved["version"], state, saved["items"])
    count = sum(i["kind"] == "todo" for i in saved["items"])
    _note(store, now, "plan", f"계획 {'수락' if action == 'accept' else '닫음'}: 할 일 {count}개")
    return True


def due_alerts(store, cfg, now, current) -> list[dict]:
    """지금 알릴 항목. 알렸다고 표시하고 결정 기록에 남긴다."""
    saved = store.day_plan(str(now.date()))
    if not saved or saved["state"] != "accepted":
        return []
    minute, found = now.hour * 60 + now.minute, []
    for item in saved["items"]:
        if (item["kind"] != "todo" or item.get("alerted")
                or not 0 <= minute - item["start"] < ALERT_WINDOW_MIN):
            continue
        item["alerted"] = "skip" if item["key"] == current or decide.in_class(now, cfg) else "sent"
        if item["alerted"] == "sent":
            found.append(item)
        _note(store, now, decide.NOTIFY if item["alerted"] == "sent" else decide.NONE,
              f"계획 알림 {'보냄' if item['alerted'] == 'sent' else '안 보냄'}: "
              f"{item['key']} {_clock(item['start'])}")
    if any(i.get("alerted") for i in saved["items"]):
        store.save_day_plan(saved["day"], saved["version"], "accepted", saved["items"])
    return found


def record_results(store, cfg, now):
    """끝난 항목마다 계획한 분과 실제로 한 분을 결정 기록에 남긴다."""
    saved = store.day_plan(str(now.date()))
    if not saved or saved["state"] != "accepted":
        return
    minute, changed = now.hour * 60 + now.minute, False
    for item in saved["items"]:
        if item["kind"] != "todo" or item.get("result") is not None:
            continue
        end = item["start"] + item["minutes"]
        if minute < end:
            continue
        first = now.replace(hour=item["start"] // 60, minute=item["start"] % 60,
                            second=0, microsecond=0)
        last = first + timedelta(minutes=item["minutes"])
        ticks = [t for t in map(from_text, store.task_ticks(item["key"], last)) if t >= first]
        item["result"] = round(len(ticks) * cfg.interval_sec / 60)
        changed = True
        _note(store, now, "plan", f"계획 {_clock(item['start'])} {item['key']} "
                                  f"{item['minutes']}분 · 실제 {item['result']}분")
    if changed:
        store.save_day_plan(saved["day"], saved["version"], "accepted", saved["items"])
