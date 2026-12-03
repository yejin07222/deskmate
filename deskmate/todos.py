"""LMS 과제와 직접 넣은 일을 한 목록으로 다룬다 (요구사항 13).

key 는 "lms:<과제 id>" 또는 "my:<id>".
"""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from .models import KST
from .store import from_text, to_text
from .times import parse_due

KEY = re.compile(r"(lms|my):([0-9]{1,18})")
KINDS = ("task", "event", "temp")
# "temp": "그냥 공부 시작"이 만드는 임시 할 일. 진행 중이거나 오늘 한 것만 남는다.
TEMP = "temp"
# 마감이 이보다 오래 지난 미완료 항목은 기본 목록에서 숨긴다.
OVERDUE_LIMIT = timedelta(days=7)


class TodoError(Exception):
    pass


@dataclass(frozen=True)
class Todo:
    key: str
    title: str
    due: datetime | None
    course: str | None
    kind: str
    done: bool
    submitted: bool = False
    online: bool = True


def _due_text(text):
    try:
        due = parse_due(text)
    except ValueError:
        raise TodoError(f"날짜 형식이 잘못됨: {text}") from None
    return None if due is None else to_text(due)


def _title(title):
    if not title.strip():
        raise TodoError("제목이 비어 있음")
    return title.strip()


def _find(store, key):
    """(출처, id). 없는 항목이면 TodoError."""
    match = KEY.fullmatch(key)
    if match:
        source, number = match[1], int(match[2])
        exists = store.has_assignment if source == "lms" else store.has_task
        if exists(number):
            return source, number
    raise TodoError(f"없는 항목: {key}")


def _find_mine(store, key) -> int:
    source, number = _find(store, key)
    if source != "my":
        raise TodoError(f"LMS 항목은 수정하거나 삭제할 수 없음: {key}")
    return number


def add(store, title, due=None, kind="task", course=None) -> str:
    if kind not in KINDS:
        raise TodoError(f"알 수 없는 종류: {kind}")
    return f"my:{store.add_task(kind, _title(title), _due_text(due), course)}"


def edit(store, key, title=None, due=None, clear_due=False):
    number = _find_mine(store, key)
    changes = {}
    if title is not None:
        changes["title"] = _title(title)
    if clear_due:
        changes["due_at"] = None
    elif due is not None:
        changes["due_at"] = _due_text(due)
    store.update_task(number, changes)


def delete(store, key):
    store.delete_task(_find_mine(store, key))


def set_done(store, key, done, now):
    _find(store, key)
    store.set_done_mark(key, done, to_text(now))


def _temp_over(store, key, now) -> bool:
    if store.get_state("session_key") == key:
        return False
    ticks = store.task_ticks(key, now)
    return not ticks or from_text(ticks[-1]).date() != now.date()


def _lms_done(row, mark) -> bool:
    submitted_at = row["submitted_at"] or row["graded_at"]
    if mark is None:
        return bool(row["online"] and (row["submitted"] or row["excused"]))
    done, changed_ts = mark
    # 직접 표시한 뒤에 제출했으면 LMS를 따른다.
    if (row["online"] and row["submitted"] and submitted_at
            and from_text(submitted_at) > from_text(changed_ts)):
        return True
    return done


def list_todos(store, include_done=False, now=None) -> list[Todo]:
    """마감 순. 마감 없는 항목은 맨 뒤.

    include_done 이 아니면 끝난 항목과 마감이 7일 넘게 지난 항목을 뺀다.
    """
    now = now or datetime.now(KST)
    marks = store.done_marks()
    items = []
    for row in store.visible_assignments():
        key = f"lms:{row['id']}"
        items.append(Todo(
            key, row["name"], parse_due(row["due_at"]), row["course"], "task",
            _lms_done(row, marks.get(key)), bool(row["submitted"]), bool(row["online"])))
    for row in store.tasks():
        key = f"my:{row['id']}"
        done = marks[key][0] if key in marks else False
        if row["kind"] == TEMP:
            done = done or _temp_over(store, key, now)
        items.append(Todo(key, row["title"], parse_due(row["due_at"]), row["course"],
                          row["kind"], done))
    items.sort(key=lambda t: (t.due is None, t.due.timestamp() if t.due else 0, t.key))
    if include_done:
        return items
    cutoff = now - OVERDUE_LIMIT
    return [t for t in items if not t.done and (t.due is None or t.due >= cutoff)]
