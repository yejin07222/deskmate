"""정답 붙이기 (요구사항 42). 정답은 평가에만 쓰고 분류에 되먹이지 않는다."""
import random
from datetime import timedelta

from .models import OWN
from .privacy import has_excluded_word
from .store import from_text, to_text
from .todos import list_todos

SIZE = 200
APART = timedelta(minutes=10)  # 같은 화면은 이만큼 떨어져야 다시 뽑는다
CHOICES = ("study", "rest", "away")
SKIP = "skip"
DAYS = 3  # 표본을 만든 날 포함 최근 며칠에서 뽑는다
SEED = 0


def stratum(ts_text, category) -> str:
    """시간대(6시간) / 최종 분류."""
    return f"{from_text(ts_text).hour // 6}/{category}"


def period(store) -> tuple | None:
    """표본을 뽑은 기간 (since, until). 예전 방식 표본이나 표본이 없으면 None."""
    since, until = store.get_state("label_since"), store.get_state("label_until")
    return (from_text(since), from_text(until)) if since and until else None


def _period_for(now) -> tuple:
    start = (now - timedelta(days=DAYS - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return start, now


def _eligible(store, cfg, since=None, until=None) -> list[dict]:
    """since, until 이 없으면(예전 방식 표본) 기간을 가리지 않는다."""
    kept = {i["ts"] for i in store.tune_labels()}
    low = to_text(since) if since else ""
    high = to_text(until) if until else "~"
    return [r for r in store.judged_all()
            if low <= r["ts"] <= high and r["ts"] not in kept
            and r["category"] is not None and r["presence"] != "excluded" and r["reason"] != OWN
            and not any(has_excluded_word(t, cfg.exclude_words) for t in (r["app"], r["title"]))]


def _queues(rows, rng) -> dict:
    """{칸: 뽑을 순서}. 칸 안에서는 날짜를 돌아가며."""
    cells = {}
    for row in rows:
        days = cells.setdefault(stratum(row["ts"], row["category"]), {})
        days.setdefault(row["ts"][:10], []).append(row)
    queues = {}
    for cell, days in sorted(cells.items()):
        piles = [rng.sample(days[day], len(days[day])) for day in sorted(days)]
        rng.shuffle(piles)
        queues[cell] = []
        while piles:
            queues[cell] += [pile.pop() for pile in piles]
            piles = [pile for pile in piles if pile]
        queues[cell].reverse()  # 뒤에서 꺼낸다
    return queues


def _take(queue, seen) -> dict | None:
    while queue:
        row = queue.pop()
        key, ts = (row["app"], row["title"]), from_text(row["ts"])
        if all(abs(ts - other) >= APART for other in seen.get(key, ())):
            seen.setdefault(key, []).append(ts)
            return row
    return None


def make_sample(store, cfg, now, seed=SEED) -> int:
    """최근 DAYS 일에서 뽑는다. 이미 있으면 그대로 둔다. 200개를 못 채우면 만들지 않는다.

    예전 방식(기간 기록 없음) 표본에 정답이 하나도 없으면 버리고 새로 뽑는다.
    """
    with store.locked():
        old = store.labels()
        if old and (period(store) or any(i["category"] is not None for i in old)):
            return len(old)
        since, until = _period_for(now)
        rows = _eligible(store, cfg, since, until)
        return _store(store, rows, since, until, seed)


def draw_test(store, cfg, since, until, seed) -> int:
    """지정한 기간에서 시험용을 뽑고 지금 표본은 고치기용으로 보관한다. 모자라면 그대로 둔다."""
    with store.locked():
        if store.get_state("label_test"):
            return len(store.labels())
        used = {i["ts"] for i in store.labels()}
        rows = [r for r in _eligible(store, cfg, since, until) if r["ts"] not in used]
        return _store(store, rows, since, until, seed, test=True)


def _store(store, rows, since, until, seed, test=False) -> int:
    queues, seen, picked = _queues(rows, random.Random(seed)), {}, []
    while len(picked) < SIZE and queues:
        for cell in list(queues):
            row = _take(queues[cell], seen)
            if row is None:
                del queues[cell]
            elif len(picked) < SIZE:
                picked.append((cell, row))
    if len(picked) < SIZE:
        return 0
    population, sampled = {}, {}
    for row in rows:
        cell = stratum(row["ts"], row["category"])
        population[cell] = population.get(cell, 0) + 1
    for cell, _ in picked:
        sampled[cell] = sampled.get(cell, 0) + 1
    random.Random(seed).shuffle(picked)  # 칸 순서로 분류를 짐작하지 못하게
    if test:
        store.keep_labels()
        store.set_state("label_test", "1")
    store.clear_labels()
    store.set_state("label_since", to_text(since))
    store.set_state("label_until", to_text(until))
    store.set_state("label_seed", str(seed))
    store.add_labels([(row["ts"], cell, population[cell] / sampled[cell])
                      for cell, row in picked])
    return len(picked)


def items(store) -> list[dict]:
    return store.labels()


def answered(store, back) -> dict | None:
    """back 번째로 최근에 답한 항목 (1이 바로 전)."""
    done = sorted((i for i in store.labels() if i["category"] is not None),
                  key=lambda i: i["labeled_ts"], reverse=True)
    return done[back - 1] if 0 < back <= len(done) else None


def summary(store) -> dict:
    """보고서용: 기간, 뽑는 방법, 칸별 뽑힘, 정답, 모름 수."""
    cells = {}
    for item in store.labels():
        cell = cells.setdefault(item["stratum"], {"sampled": 0, "labeled": 0, "skipped": 0})
        cell["sampled"] += 1
        if item["category"] == SKIP:
            cell["skipped"] += 1
        elif item["category"] is not None:
            cell["labeled"] += 1
    return {"period": period(store), "days": DAYS, "seed": int(store.get_state("label_seed") or SEED),
            "test": bool(store.get_state("label_test")), "apart_min": APART.seconds // 60,
            "cells": dict(sorted(cells.items())),
            "skipped": sum(c["skipped"] for c in cells.values())}


def todos_at(store, ts) -> list:
    """그 시각에 아직 끝나지 않았던 할 일."""
    marks = store.done_marks()
    submitted = {f"lms:{a['id']}": a["submitted_at"] for a in store.visible_assignments()}
    found = []
    for todo in list_todos(store, include_done=True, now=ts):
        if todo.kind == "event":
            continue
        if todo.done or todo.submitted:
            ended = [from_text(text) for text in (
                marks.get(todo.key, (False, None))[1], submitted.get(todo.key)) if text]
            if not ended or max(ended) <= ts:
                continue
        found.append(todo)
    return found


def answer(store, cfg, ts, choice, now) -> bool:
    with store.locked():
        item = next((i for i in store.labels() if i["ts"] == ts), None)
        if item is None:
            return False
        if choice in CHOICES or choice == SKIP:
            category, todo_key = choice, None
        elif any(t.key == choice for t in todos_at(store, from_text(ts))):
            category, todo_key = "task", choice
        else:
            return False
        store.set_label(ts, category, todo_key, to_text(now))
        if category == SKIP and item["category"] != SKIP:
            _replace(store, cfg, item["stratum"])
        return True


def _replace(store, cfg, cell):
    """같은 기간과 같은 칸에서 하나 더. 칸이 비면 다른 칸에서, 모두 비면 그대로."""
    taken = store.labels()
    used = {i["ts"] for i in taken}
    rows = _eligible(store, cfg, *(period(store) or ()))
    seen = {}
    for row in rows:
        if row["ts"] in used:
            seen.setdefault((row["app"], row["title"]), []).append(from_text(row["ts"]))
    queue = _queues([r for r in rows if r["ts"] not in used], random.Random(len(taken)))
    row = _take(queue.get(cell, []), seen)
    for other in sorted(queue):  # 같은 칸이 비었으면 다른 칸에서
        row = row or _take(queue[other], seen)
    if row:
        cell = stratum(row["ts"], row["category"])
        weight = next((i["weight"] for i in taken if i["stratum"] == cell), 1.0)
        store.add_labels([(row["ts"], cell, weight)])
