"""틱 하나를 분류한다 (요구사항 16). 위에서부터 먼저 맞는 규칙을 쓴다."""
import re
from dataclasses import dataclass

from .models import AWAY, EXCLUDED, READING
from .privacy import has_excluded_word
from .study import is_study_material
from .windows import file_name

TASK, STUDY, REST = "task", "study", "rest"
_COMMON = re.compile(
    "(과제|숙제|퀴즈|레포트|리포트|보고서|발표|시험|중간고사|기말고사|실습|"
    "assignment|homework|hw|quiz|report|project|lab)[0-9]*")


@dataclass(frozen=True)
class Result:
    category: str | None
    todo_key: str | None
    rule: int


def normalize(text: str | None) -> str:
    """대소문자·공백·기호를 무시한다."""
    return "".join(c for c in (text or "").casefold() if c.isalnum())


def named_todos(text, todos) -> list:
    """이름이 text 에 분명히 들어 있는 할 일."""
    haystack = normalize(text)
    found = []
    for todo in todos:
        course = normalize(todo.course)
        names = (normalize(todo.title), normalize(todo.original))
        name = next((n for n in names if n and n in haystack), "")
        if not name:
            continue
        if (len(name) < 4 or _COMMON.fullmatch(name)) and not (course and course in haystack):
            continue
        found.append(todo)
    return found


def _pick(title, todos, started) -> str | None:
    found = named_todos(title, todos)
    if any(t.key == started for t in found):
        return started
    haystack = normalize(title)
    with_course = [t for t in found if t.course and normalize(t.course) in haystack]
    found = with_course or found
    if not found:
        return None
    longest = max(len(normalize(t.title)) for t in found)
    best = [t for t in found if len(normalize(t.title)) == longest]
    return best[0].key if len(best) == 1 else None


def classify(app, title, presence, todos, cfg, started=None, links=None, file=None) -> Result:
    if presence == EXCLUDED:
        return Result(None, None, 1)
    if presence == AWAY:
        return Result(AWAY, None, 2)
    key = _pick(title, todos, started)
    if key:
        return Result(TASK, key, 3)
    if started:
        if any(has_excluded_word(t, cfg.rest_words) for t in (title, app)):
            return Result(REST, None, 4)
        return Result(TASK, started, 5)
    linked = (links or {}).get(file or file_name(title), ())
    if len(linked) == 1:
        (key,) = linked
        if any(t.key == key for t in todos):
            return Result(TASK, key, 6)
    haystack = normalize(title)
    if (presence == READING or is_study_material(app, title, cfg)
            or any(normalize(t.course) and normalize(t.course) in haystack for t in todos)):
        return Result(STUDY, None, 7)
    return Result(REST, None, 8)
