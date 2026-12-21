"""배운 창이 없는 할 일의 "추정 환경" (PLAN.md ⑮). 파일 이름은 여기와 화면에만 있다."""
import os
import re
from dataclasses import replace

from . import env_remove, environment, todos
from .classify import _COMMON, normalize
from .launcher import _OPENABLE
from .privacy import has_excluded_word
from .recent_files import _is_hidden

FILES, OTHERS = 3, 3  # 파일 수, 같은 과목에서 가져올 프로그램과 웹 수
SCAN_LIMIT = 20000  # 폴더에서 살필 파일 수


def candidates(recent, folders) -> list[tuple]:
    """(경로, 수정 시각). recent: 최근 파일 (경로, 시각). folders 는 숨김을 뺀다."""
    found = {path: time.timestamp() for path, time in recent}
    seen = 0
    for folder in folders:
        for root, directories, names in os.walk(folder):
            directories[:] = [d for d in directories
                              if not _is_hidden(os.path.join(root, d), d)]
            for name in names:
                seen += 1
                if seen > SCAN_LIMIT:
                    return list(found.items())
                path = os.path.join(root, name)
                if _is_hidden(path, name):
                    continue
                try:
                    found[path] = os.path.getmtime(path)
                except OSError:
                    continue
    return list(found.items())


def _words(todo, short) -> set:
    """파일 이름에서 찾을 말: 과목의 짧은 이름과 과제 이름의 핵심 단어."""
    words = {normalize(w) for w in re.split(r"[\W_]+", todo.title)
             if not _COMMON.fullmatch(normalize(w))}
    if todo.course:
        words.add(normalize(short(todo.course)))
    return {w for w in words if len(w) >= 2 and not w.isdigit()}


def _files(cfg, todo, listed, short) -> tuple:
    words = _words(todo, short)
    picked = {}
    for path, _ in sorted(listed, key=lambda item: item[1], reverse=True):
        name = os.path.basename(path)
        stem, extension = os.path.splitext(name)
        if (extension.lower() not in _OPENABLE or name in picked
                or has_excluded_word(path, cfg.exclude_words)
                or not any(word in normalize(stem) for word in words)):
            continue
        picked[name] = path
        if len(picked) == FILES:
            break
    return tuple(sorted(picked.items()))


def _course(store, todo, now, interval_sec) -> tuple[tuple, tuple]:
    """같은 과목의 다른 할 일이 배운 (프로그램, 웹). 최근에 한 일부터."""
    if not todo.course:
        return (), ()
    others = [t for t in todos.list_todos(store, include_done=True, now=now)
              if t.key != todo.key and t.course == todo.course]
    others.sort(key=lambda t: (store.task_ticks(t.key, now) or [""])[-1], reverse=True)
    programs, web = {}, {}
    for other in others:
        env = environment.build(store, other.key, now, interval_sec)
        gone = env_remove.removed(store, other.key)
        for app, path in env.programs:
            if ("program", app) not in gone and len(programs) < OTHERS:
                programs.setdefault(app, path)
        for url, app in env.web:
            if ("web", url) not in gone and len(web) < OTHERS:
                web.setdefault(url, app)
    return tuple(sorted(programs.items())), tuple(web.items())


def fill(store, cfg, key, env, now, listed, short) -> tuple:
    """(환경, 추정한 항목들). 배운 것(물려받은 것 포함)이 있으면 env 그대로.

    listed() -> [(경로, 수정 시각)], short(과목 이름) -> 짧은 이름.
    """
    if env.files or env.programs or env.web:
        return env, set()
    todo = next((t for t in todos.list_todos(store, include_done=True, now=now)
                 if t.key == key), None)
    if todo is None:
        return env, set()
    files = _files(cfg, todo, listed(), short)
    programs, web = _course(store, todo, now, cfg.interval_sec)
    guessed = ({("file", name) for name, _ in files} | {("program", app) for app, _ in programs}
               | {("web", url) for url, _ in web})
    used = tuple(app for app, _ in programs)
    return replace(env, files=files, programs=programs, web=web, used=used), guessed
