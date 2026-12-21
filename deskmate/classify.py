"""틱 하나를 분류한다 (요구사항 16). 위에서부터 먼저 맞는 규칙을 쓴다."""
import re
from dataclasses import dataclass
from datetime import timedelta

from .models import ACTIVE, AWAY, EXCLUDED, READING
from .privacy import has_excluded_word
from .study import is_study_material
from .windows import file_name

TASK, STUDY, REST = "task", "study", "rest"
_COMMON = re.compile(
    "(과제|숙제|퀴즈|레포트|리포트|보고서|발표|시험|중간고사|기말고사|실습|"
    "assignment|homework|hw|quiz|report|project|lab)[0-9]*")


BROWSERS = ("chrome.exe", "whale.exe", "msedge.exe", "firefox.exe")
FLOW = timedelta(minutes=10)  # 브라우저가 따르는 직전 흐름


def program_kind(app, cfg) -> str | None:
    """게임은 휴식, 문서와 코딩은 공부, 그 밖은 None."""
    name = (app or "").lower()
    if name in {p.lower() for p in cfg.game_programs}:
        return REST
    if name in {p.lower() for p in cfg.work_programs}:
        return STUDY
    return None


def is_messenger(app, cfg) -> bool:
    return (app or "").lower() in {p.lower() for p in cfg.messenger_programs}


def context(history, cfg, ts) -> tuple:
    """ts 앞의 기록(시간 순)에서 (직전 10분의 흐름, 마지막으로 읽힌 프로그램이 게임인가)."""
    flow = game = None
    for record in reversed(history):
        if record.ts >= ts or not record.app:
            continue
        kind = program_kind(record.app, cfg)
        if game is None:
            game = kind == REST
        if ts - record.ts > FLOW:
            break
        if kind:
            flow = kind
            break
    return flow, bool(game)


@dataclass(frozen=True)
class Result:
    category: str | None
    todo_key: str | None
    rule: int


def normalize(text: str | None) -> str:
    """대소문자, 공백, 기호를 무시한다."""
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


def classify(app, title, presence, todos, cfg, started=None, links=None, file=None, flow=None,
             after_game=False) -> Result:
    if presence == EXCLUDED:
        return Result(None, None, 1)
    if presence == AWAY:
        return Result(AWAY, None, 2)
    key = _pick(title, todos, started)
    if key:
        return Result(TASK, key, 3)
    if presence == READING and not app and after_game:  # 게임 직후 창이 안 읽히는 공부 모드
        return Result(REST, None, 9)
    if started and not is_messenger(app, cfg):
        if any(has_excluded_word(t, cfg.rest_words) for t in (title, app)):
            return Result(REST, None, 4)
        return Result(TASK, started, 5)
    linked = (links or {}).get(file or file_name(title), ())
    if len(linked) == 1:
        (key,) = linked
        if any(t.key == key for t in todos):
            return Result(TASK, key, 6)
    if presence == ACTIVE:
        kind = program_kind(app, cfg)
        if kind:
            return Result(kind, None, 9 if kind == REST else 10)
        if flow and app.lower() in BROWSERS and not (
                flow == STUDY and any(has_excluded_word(title, (w,)) for w in cfg.rest_words)):
            return Result(flow, None, 11)
    haystack = normalize(title)
    if (presence == READING or is_study_material(app, title, cfg)
            or any(normalize(t.course) and normalize(t.course) in haystack for t in todos)):
        return Result(STUDY, None, 7)
    return Result(REST, None, 8)
