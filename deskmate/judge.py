"""규칙으로 애매한 틱을 앞뒤, 내 답, LLM 으로 정한다 (요구사항 18, 19).

순서: 내가 그 제목에 답한 것 > 앞뒤가 같은 할 일 > 기억한 LLM 답 > LLM > 되묻기.
"""
import threading
from dataclasses import replace
from datetime import timedelta

from . import clue, control
from .classify import REST, STUDY, TASK, classify
from .models import ACTIVE
from .privacy import has_excluded_word
from .sanitize import blocked, mask
from .store import from_text, to_text
from .todos import list_todos

NEAR = timedelta(minutes=5)       # 앞뒤로 보는 거리
CALL_AFTER_SEC = 60               # 같은 제목이 이만큼 쌓이면 LLM
ASK_AFTER_SEC = 120               # 이만큼 이어지면 되묻기
FORGET = timedelta(hours=1)
UNKNOWN = "unknown"


def open_todos(store, now) -> list:
    return [t for t in list_todos(store, include_done=True, now=now)
            if not t.done and not t.submitted and t.kind != "event"]


def title_key(app, title) -> tuple[str, str]:
    return app.lower(), mask(title)


class Judge:
    def __init__(self, store, cfg, llm=None, run=None):
        self.store, self.cfg, self.llm = store, cfg, llm
        self._run = run or (lambda work: threading.Thread(target=work, daemon=True).start())
        self._lock = threading.RLock()
        self._pending = {}  # 제목 키: {"times": [...], "last": ts, "near": 앞의 할 일 | None}
        self._current = None  # 지금 이어지는 애매한 제목
        self._asking_llm = set()
        self._failed = set()

    # ---- 틱마다 ----

    def apply(self, records, activities) -> list:
        """방금 저장한 틱들을 보고 필요하면 분류를 바꾼다. 바뀐 활동을 돌려준다."""
        if not records:
            return activities
        with self._lock:
            now = records[-1].ts
            todos = open_todos(self.store, now)
            hand_study = control.is_hand_study(self.store)
            rows = []
            for record, activity in zip(records, activities):
                vague = self._vague(record, activity, todos, hand_study)
                rows.append((record, activity, vague))
            self.store.add_judgments(
                [(r.ts, a.category, a.todo_key, a.rule, v) for r, a, v in rows])
            for record, activity, vague in rows:
                if vague:
                    self._see_vague(record, todos, activity.file)
                else:
                    self._current = None
                    if activity.category == TASK:
                        self._bridge(record.ts, activity.todo_key)
            self._call_due(now, todos)
            latest = {a.ts: a for a in self.store.activity_between(records[0].ts, now)}
            return [replace(a, category=latest[a.ts].category, todo_key=latest[a.ts].todo_key)
                    if a.ts in latest else a for a in activities]

    def _vague(self, record, activity, todos, hand_study) -> bool:
        if hand_study or record.presence != ACTIVE or not record.title:
            return False
        # 프로그램 종류(10)나 흐름(11)으로 본 공부도 어느 할 일인지는 더 좁힐 수 있다.
        if activity.rule == 7 or (activity.rule in (10, 11) and activity.category == STUDY):
            return bool(todos)
        return activity.rule == 8 and not any(
            has_excluded_word(text, self.cfg.rest_words)
            for text in (record.title, record.app))

    def _see_vague(self, record, todos, file=None):
        key, ts = title_key(record.app, record.title), to_text(record.ts)
        # 단서가 없으면 LLM 에게 할 일을 고르게 하지 않고, 기억도 쓰지 않는다.
        found = clue.has_clue(self.store, record.title, file, todos)
        gap = timedelta(seconds=3 * self.cfg.interval_sec)
        current = self._current
        if current is None or current["key"] != key or record.ts - current["last"] > gap:
            current = self._current = {"key": key, "since": record.ts, "count": 0,
                                       "clue": False}
        current["clue"] = current["clue"] or found
        current["count"] += 1
        current["last"] = record.ts
        current["near"] = self._before(current["since"])

        answer = self.store.title_answer(*key)
        if answer is not None:
            self._settle(answer, [ts], todos, "answer")
            return
        cached = self._cached(key, todos) if found else None
        if cached is not None:
            earlier = self._pending.pop(key, {"times": []})["times"]
            self._settle(cached, earlier + [ts], todos, "llm")
            return
        pending = self._pending.setdefault(key, {"times": []})
        pending["clue"] = pending.get("clue", False) or found
        pending["times"].append(ts)
        pending["last"] = record.ts
        pending["near"] = current["near"]
        pending["front"] = record

    def _before(self, ts):
        """직전(5분 안)의 확실한 분류가 할 일이면 (key, 그 시각)."""
        for row in reversed(self.store.judged_between(ts - NEAR, ts)):
            if not row["vague"] and row["category"] is not None:
                return ((row["todo_key"], from_text(row["ts"]))
                        if row["category"] == TASK else None)
        return None

    def _bridge(self, ts, todo_key):
        """직전과 직후의 확실한 분류가 같은 할 일이면 사이의 애매한 틱도 그 할 일."""
        between = []
        for row in reversed(self.store.judged_between(ts - 2 * NEAR, ts - timedelta(seconds=1))):
            if row["vague"]:
                between.append(row)
                continue
            if row["category"] != TASK or row["todo_key"] != todo_key:
                return
            before = from_text(row["ts"])
            times = [r["ts"] for r in between if r["source"] != "answer"
                     and from_text(r["ts"]) - before <= NEAR and ts - from_text(r["ts"]) <= NEAR]
            if times:
                self.store.set_judged(times, TASK, todo_key, "neighbor")
                for pending in self._pending.values():
                    pending["times"] = [t for t in pending["times"] if t not in times]
                self._pending = {k: p for k, p in self._pending.items() if p["times"]}
            return

    def _neighbor_possible(self, near, last_vague_run, key, now) -> bool:
        """앞이 할 일이고, 아직 5분이 안 됐고, 같은 애매한 화면이 이어지는 중."""
        return bool(near) and last_vague_run == key and now - near[1] <= NEAR

    def _settle(self, answer, times, todos, source):
        """내 답이나 LLM 답을 틱에 반영한다."""
        category, todo_key = answer["category"], answer["todo_key"]
        if category in (None, UNKNOWN):
            return
        if category == TASK and not any(t.key == todo_key for t in todos):
            return
        self.store.set_judged(times, category, todo_key, source)

    def _cached(self, key, todos) -> dict | None:
        """지금 모델의 기억. 끝났거나 없어진 할 일을 가리키면 쓰지 않는다."""
        if self.llm is None:
            return None
        row = self.store.cached_title(*key, self.llm.model)
        if row and row["category"] == TASK and not any(t.key == row["todo_key"] for t in todos):
            return None
        return row

    # ---- LLM ----

    def _call_due(self, now, todos):
        running = self._current["key"] if self._current else None
        for key, pending in list(self._pending.items()):
            if now - pending["last"] > FORGET:
                del self._pending[key]
                continue
            if (self.llm is None or not pending.get("clue") or key in self._asking_llm
                    or not self.llm.ready()
                    or len(pending["times"]) * self.cfg.interval_sec < CALL_AFTER_SEC
                    or self._neighbor_possible(pending["near"], running, key, now)):
                continue
            record = pending["front"]
            if blocked(self.cfg, record.app, record.title):
                continue
            payload, schema, ids = self.request(record, todos)
            self._asking_llm.add(key)
            self._run(lambda *a, key=key, p=payload, s=schema, i=ids: self._ask(key, p, s, i, now))

    def _ask(self, key, payload, schema, ids, now):
        try:
            answer = self.llm.ask("classify", payload, schema)
            with self._lock:
                if answer is None:
                    self._failed.add(key)
                    return
                self._failed.discard(key)
                choice = UNKNOWN if answer["confidence"] == "low" else answer["choice"]
                category, todo_key = (TASK, ids[choice]) if choice in ids else (choice, None)
                self.store.cache_title(*key, self.llm.model, category, todo_key, now)
                times = self._pending.pop(key, {"times": []})["times"]
                self._settle({"category": category, "todo_key": todo_key}, times,
                             open_todos(self.store, now), "llm")
        finally:
            self._asking_llm.discard(key)

    def _item(self, app, title) -> dict | None:
        if blocked(self.cfg, app, title):
            return None
        return {"app": app, "title": mask(title)}

    def request(self, record, todos, until=None):
        """(보낼 내용, 답 스키마, {T번호: 할 일 key}). 모든 항목을 지금 설정으로 거른다.

        until 이 있으면 그때까지의 내 답만 예시로 쓴다 (평가).
        """
        recent = self.store.records_between(record.ts - 2 * NEAR, record.ts)
        around, seen = [], {title_key(record.app, record.title)}
        for other in reversed(recent):
            if not other.title or title_key(other.app, other.title) in seen:
                continue
            seen.add(title_key(other.app, other.title))
            item = self._item(other.app, other.title)
            if item:
                around.append(item)
        listed, ids = [], {}
        for todo in todos:
            if any(has_excluded_word(t, self.cfg.exclude_words)
                   for t in (todo.title, todo.course)):
                continue
            number = f"T{len(ids) + 1}"
            ids[number] = todo.key
            listed.append({"id": number, "title": mask(todo.title), "course": mask(todo.course)})
        payload = {
            "front": self._item(record.app, record.title),
            "around": around[:8],
            "sound": [item for item in (self._item(a.app, a.title) for a in record.audio) if item],
            "input": record.reason == "input",
            "switches": sum((a.app, a.title) != (b.app, b.title)
                            for a, b in zip(recent, recent[1:])),
            "todos": listed,
            "examples": self._examples(ids, until),
        }
        choices = [*ids, STUDY, REST, UNKNOWN]
        schema = {
            "type": "object", "additionalProperties": False,
            "required": ["choice", "confidence", "reason"],
            "properties": {"choice": {"type": "string", "enum": choices},
                           "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                           "reason": {"type": "string"}}}
        return payload, schema, ids

    def _examples(self, ids, until=None) -> list[dict]:
        numbers = {key: number for number, key in ids.items()}
        examples = []
        for row in self.store.title_answers():
            if until and from_text(row["ts"]) > until:
                continue
            answer = numbers.get(row["todo_key"]) if row["category"] == TASK else row["category"]
            item = self._item(row["app"], row["title"])
            if answer and item:
                examples.append({**item, "answer": answer})
        return examples[:5]

    # ---- 되묻기 ----

    def question(self, now) -> dict | None:
        """물어볼 만한 지금 화면: {app, title, since}. 아니면 None."""
        with self._lock:
            current = self._current
            if (current is None
                    or now - current["last"] > timedelta(seconds=3 * self.cfg.interval_sec)
                    or current["count"] * self.cfg.interval_sec < ASK_AFTER_SEC):
                return None
            key = current["key"]
            if (self.store.title_answer(*key) is not None
                    or blocked(self.cfg, *key)
                    or self._neighbor_possible(current["near"], key, key, now)):
                return None
            cached = self._cached(key, open_todos(self.store, now)) if current["clue"] else None
            if cached is not None:
                if cached["category"] != UNKNOWN:
                    return None
            elif (current["clue"] and self.llm is not None and self.llm.ready()
                  and key not in self._failed):
                return None  # LLM 의 답을 먼저 기다린다 (단서 없는 화면은 부르지 않으니 기다리지 않는다)
            return {"app": key[0], "title": key[1], "since": current["since"]}

    def forget(self, key):
        with self._lock:
            self._pending.pop(key, None)
