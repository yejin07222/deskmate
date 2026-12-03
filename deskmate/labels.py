"""정답 붙이기 (요구사항 42). 정답은 평가에만 쓰고 분류에 되먹이지 않는다."""
import random
from datetime import timedelta

from .privacy import has_excluded_word
from .store import from_text, to_text
from .todos import list_todos

SIZE = 200
APART = timedelta(minutes=10)  # 같은 화면은 이만큼 떨어져야 다시 뽑는다
CHOICES = ("study", "rest", "away")
SKIP = "skip"


def stratum(ts_text, category) -> str:
    """시간대(6시간) / 최종 분류."""
    return f"{from_text(ts_text).hour // 6}/{category}"


def _eligible(store, cfg) -> list[dict]:
    return [r for r in store.judged_all()
            if r["category"] is not None and r["presence"] != "excluded"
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


def make_sample(store, cfg, now, seed=0) -> int:
    """이미 있으면 그대로 둔다. 200개를 못 채우면 만들지 않는다."""
    with store.locked():
        if store.labels():
            return len(store.labels())
        rows = _eligible(store, cfg)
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
        store.add_labels([(row["ts"], cell, population[cell] / sampled[cell])
                          for cell, row in picked])
        return len(picked)


def items(store) -> list[dict]:
    return store.labels()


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
    """같은 칸에서 하나 더. 남은 것이 없으면 그대로."""
    taken = store.labels()
    used = {i["ts"] for i in taken}
    rows = _eligible(store, cfg)
    seen = {}
    for row in rows:
        if row["ts"] in used:
            seen.setdefault((row["app"], row["title"]), []).append(from_text(row["ts"]))
    queue = _queues([r for r in rows if r["ts"] not in used], random.Random(len(taken)))
    row = _take(queue.get(cell, []), seen)
    if row:
        weight = next(i["weight"] for i in taken if i["stratum"] == cell)
        store.add_labels([(row["ts"], cell, weight)])
