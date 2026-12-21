"""이름 앞부분이 같은 예전 할 일의 작업 환경을 물려받는다 (PLAN.md)."""
import json
import re

from . import env_remove, environment, todos

MIN_STEM = 2
_JOIN = re.compile(r"[-_]")
_NUMBER = re.compile(r"[\d\s]+$")


def stem(title: str) -> str:
    """"-", "_" 앞부분, 없으면 끝 숫자를 뗀 이름. 너무 짧으면 빈 문자열."""
    parts = _JOIN.split(title, maxsplit=1)
    text = parts[0] if len(parts) > 1 else _NUMBER.sub("", title)
    text = text.strip().casefold()
    return text if len(text) >= MIN_STEM else ""


def _learned(store, key, now, interval_sec) -> list[tuple]:
    """물려줄 수 있는 [종류, 값, 경로]. 뺀 항목과 LMS 페이지는 없다."""
    env = environment.build(store, key, now, interval_sec)
    items = ([("file", name, path) for name, path in env.files]
             + [("used" if app in env.used else "program", app, path)
                for app, path in env.programs]
             + [("web", url, app) for url, app in env.web])
    gone = env_remove.removed(store, key)
    return [item for item in items
            if ("program" if item[0] == "used" else item[0], item[1]) not in gone]


def find(store, todo, now, interval_sec):
    """(후보 할 일, 물려줄 목록). 물을 것이 없으면 None."""
    name = stem(todo.title)
    if not name or todo.kind == todos.TEMP or _learned(store, todo.key, now, interval_sec):
        return None
    found = []
    for other in todos.list_todos(store, include_done=True, now=now):
        if other.key == todo.key or other.kind == todos.TEMP or stem(other.title) != name:
            continue
        if todo.key.startswith("lms:") and other.course != todo.course:
            continue
        items = _learned(store, other.key, now, interval_sec)
        if items:
            ticks = store.task_ticks(other.key, now)
            found.append((ticks[-1] if ticks else "", other.key, other, items))
    if not found:
        return None
    *_, other, items = max(found, key=lambda f: f[:2])
    return other, json.dumps(items, ensure_ascii=False)
