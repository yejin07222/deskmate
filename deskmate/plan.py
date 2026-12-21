"""오늘 계획 (PLAN.md ⑤-1). 규칙으로만 만든다. 저장소는 읽기만 한다."""
import json
import math
import re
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
                      "title": todo.title, "why": ", ".join(why),
                      "text": f"{_clock(start)} {todo.title} {totals.duration(minutes * 60)}"})
    for row in fixed:
        if row["minute"] + 1 <= now.hour * 60 + now.minute:
            continue
        name = routine.label(store, row["kind"], row["value"]).removesuffix(".exe")
        unit = {"daily": "매일", "weekdays": "평일"}.get(row["unit"], "매주")
        items.append({"start": row["minute"], "minutes": row["duration_min"], "kind": "fixed",
                      "key": f"routine:{row['id']}", "title": name,
                      "why": f"{unit} {_clock(row['minute'])}, 최근 {row['days']}일 함",
                      "text": f"{_clock(row['minute'])} {name}"})
    return sorted(items, key=lambda i: (i["start"], i["key"]))


# ---- 오늘의 계획 상태 (표 day_plans). 결정 기록에도 남긴다.
ALERT_WINDOW_MIN = decide.ROUTINE_WINDOW_MIN


def _note(store, now, action, reason):
    store.add_decision(now, json.dumps({"plan": str(now.date())}), action, reason, None)


def _text(item) -> str:
    if item["kind"] != "todo":
        return item["text"]
    length = totals.duration(item["minutes"] * 60)
    when = _clock(item["start"]) if item["start"] is not None else "자리 없음"
    return f"{when} {item['title']} {length}"


LENGTHS = tuple(range(30, 241, 30))
_TIME = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)")


def reflow(cfg, now, items) -> list[dict]:
    """순서대로 수업과 반복 일과 직접 정한 줄을 피해 가장 이른 빈 곳에 놓는다. 시각 순으로 돌려준다."""
    todos = [i for i in items if i["kind"] == "todo"]
    others = [i for i in items if i["kind"] != "todo"]
    pinned = [i for i in todos if i.get("pinned") and i["start"] is not None]
    busy = (list(decide._classes(cfg, now))
            + [(i["start"], i["start"] + max(i["minutes"], 10)) for i in others]
            + [(i["start"], i["start"] + i["minutes"]) for i in pinned])
    spans, cursor = _free_spans(cfg, now, busy), 0
    for item in todos:
        if any(item is fixed for fixed in pinned):
            continue
        item["start"] = None
        for span in spans:
            start = max(span[0], cursor)
            if span[1] - start >= item["minutes"]:
                item["start"], cursor = start, start + item["minutes"] + GAP_MIN
                break
    for item in todos:
        item["text"] = _text(item)
    order = {id(i): n for n, i in enumerate(items)}
    return sorted(items, key=lambda i: (i["start"] is None, i["start"] or 0, order[id(i)]))


def change(store, cfg, now, todos, op, form) -> int:
    """고치는 중인 계획을 바꾼다. 200, 또는 400, 404, 409."""
    saved = store.day_plan(str(now.date()))
    if not saved or saved["state"] != "editing":
        return 409
    items = saved["items"]
    before = {i["key"]: i["start"] for i in items}
    try:
        index = int(form.get("index", "-1"))
    except ValueError:
        return 400
    target = items[index] if 0 <= index < len(items) and items[index]["kind"] == "todo" else None
    if op == "add":
        known = {t.key: t for t in todos}
        key = form.get("key", "")
        if key not in known:
            return 404
        if any(i["key"] == key for i in items):
            return 409
        items.append({"start": None, "minutes": DEFAULT_MIN, "kind": "todo", "key": key,
                      "title": known[key].title, "why": "직접 넣음", "text": ""})
    elif op not in ("up", "down", "remove", "length", "start") or target is None:
        return 400
    elif op in ("up", "down"):
        order = [i for i in items if i["kind"] == "todo"]
        here = order.index(target)
        there = here + (-1 if op == "up" else 1)
        if 0 <= there < len(order):
            order[here], order[there] = order[there], order[here]
            order[here]["pinned"] = order[there]["pinned"] = False
            items = order + [i for i in items if i["kind"] != "todo"]
    elif op == "remove":
        items.remove(target)
    elif op == "length":
        if not form.get("value", "").isdigit() or int(form["value"]) not in LENGTHS:
            return 400
        target["minutes"], target["pinned"] = int(form["value"]), False
    else:  # start
        match = _TIME.fullmatch(form.get("value", "").strip())
        if not match:
            return 400
        target["start"], target["pinned"] = int(match[1]) * 60 + int(match[2]), True
    items = reflow(cfg, now, items)
    for item in items:  # 시각이 바뀐 줄은 알림과 결과를 새로 센다
        if before.get(item["key"]) != item["start"]:
            item.pop("alerted", None)
            item.pop("result", None)
    store.save_day_plan(saved["day"], saved["version"], "editing", items)
    return 200


def show(store, cfg, now, todos) -> dict | None:
    """위 칸에 보일 오늘 계획. 닫았거나 보일 것이 없으면 None."""
    day = str(now.date())
    saved = store.day_plan(day)
    if saved and saved["state"] == "closed":
        return None
    ended = classes_ended(cfg, now)
    if saved and (saved["state"] in ("accepted", "editing") or saved["version"] == ended):
        return saved
    items = build(store, cfg, now, todos)
    if not items:
        return None
    store.add_plan_version(day, "auto", items, now)
    return store.save_day_plan(day, ended, "shown", items)


def respond(store, now, action) -> bool:
    """[이대로 하기] accept, [닫기] close, [고치기] edit. 지금 상태에서 할 수 없으면 False."""
    day = str(now.date())
    saved = store.day_plan(day)
    allowed = {"accept": ("shown", "editing"), "close": ("shown",), "edit": ("shown", "accepted")}
    if not saved or action not in allowed or saved["state"] not in allowed[action]:
        return False
    items = saved["items"]
    count = sum(i["kind"] == "todo" for i in items)
    state = {"accept": "accepted", "close": "closed", "edit": "editing"}[action]
    store.save_day_plan(day, saved["version"], state, items)
    if action == "accept" and saved["state"] == "editing":
        first = [v for v in store.plan_versions(day) if v["source"] == "auto"][-1]["items"]
        store.add_plan_version(day, "user", items, now)
        _note(store, now, "plan", f"계획 고침 확정: 처음 {sum(i['kind'] == 'todo' for i in first)}개 "
                                  f"→ 고친 뒤 {count}개")
    else:
        label = {"accept": "수락", "close": "닫음", "edit": "고치기 시작"}[action]
        _note(store, now, "plan", f"계획 {label}: 할 일 {count}개")
    return True


def due_alerts(store, cfg, now, current) -> list[dict]:
    """지금 알릴 항목. 알렸다고 표시하고 결정 기록에 남긴다."""
    saved = store.day_plan(str(now.date()))
    if not saved or saved["state"] != "accepted":
        return []
    minute, found = now.hour * 60 + now.minute, []
    for item in saved["items"]:
        if (item["kind"] != "todo" or item.get("alerted") or item["start"] is None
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
        if item["kind"] != "todo" or item.get("result") is not None or item["start"] is None:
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
                                  f"{item['minutes']}분, 실제 {item['result']}분")
    if changed:
        store.save_day_plan(saved["day"], saved["version"], "accepted", saved["items"])
