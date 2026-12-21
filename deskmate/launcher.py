"""작업 환경 열기와 열기 기록 (요구사항 21). "시작"과 이어하기가 함께 쓴다."""
import os
from datetime import datetime
from urllib.parse import unquote, unquote_plus, urlsplit

from . import env_remove, environment, history, session
from .models import KST
from .privacy import WEB_BROWSERS, has_excluded_word
from .windows import DOCUMENT_EXTENSIONS, item_of, segments, visible_windows

_OPENABLE = {"." + e for e in DOCUMENT_EXTENSIONS}
_FIRST, _LAST = datetime(2000, 1, 1, tzinfo=KST), datetime(9999, 1, 1, tzinfo=KST)


def os_open(target: str, program: str | None = None):
    """윈도우의 연결 프로그램으로 연다. program 이 있으면 그 브라우저로. 실패하면 OSError."""
    if program and os.path.isfile(program):
        os.startfile(program, arguments=target)
        return
    folder = os.path.dirname(target)
    if os.path.isfile(target):
        os.startfile(target, cwd=folder)
    else:
        os.startfile(target)


def _safe_url(url, lms_url) -> bool:
    """설정한 LMS 와 같은 호스트의 https 만."""
    try:
        target, base = urlsplit(url), urlsplit(lms_url)
    except ValueError:
        return False
    return (target.scheme == "https" and bool(base.netloc)
            and target.netloc.lower() == base.netloc.lower())


def _safe_web_url(url, words) -> bool:
    """호스트가 있는 http/https 이고 공백, 따옴표, 제어 문자와 제외 단어가 없는 것만."""
    if any(c.isspace() or c in "\"'" or not c.isprintable() for c in url):
        return False
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return False
    return (parts.scheme in ("http", "https") and bool(host)
            and not any(has_excluded_word(text, words)
                        for text in (url, unquote(url), unquote_plus(url))))


def targets(store, cfg, env, key=None) -> list[tuple]:
    """열 수 있는 (항목, 여는 대상). 경로를 모르거나 열면 안 되는 것, key 에서 뺀 것은 빠진다."""
    def clean(path):
        return path and not has_excluded_word(path, cfg.exclude_words)

    result = [(("file", name), path) for name, path in env.files
              if clean(path) and os.path.splitext(path)[1].lower() in _OPENABLE]
    web = [(url, app) for url, app in env.web if _safe_web_url(url, cfg.exclude_words)]
    # 주소를 열 브라우저는 따로 켜지 않는다 (빈 창이 하나 더 뜬다).
    browsers = {app for _, app in web}
    result += [(("program", app), path) for app, path in env.programs
               if app not in browsers and clean(path) and path.lower().endswith(".exe")]
    if env.url and _safe_url(env.url, cfg.lms_url):
        result.append((("url", env.url), env.url))
    for url, app in web:
        exe = store.exe_path(app)
        if not (clean(exe) and exe.lower().endswith(".exe")):
            exe = None  # 경로를 모르면 기본 브라우저
        result.append((("web", url), (url, exe)))
    gone = env_remove.removed(store, key) if key else set()
    return [(item, target) for item, target in result if item not in gone]


def open_web_items(store, cfg, key, windows, playing=()) -> set:
    """브라우저 창 제목이나 재생 제목이 저장한 탭 제목과 같은 주소."""
    shown = [(w.app.lower(), w.title) for w, _ in visible_windows(windows, cfg)
             if w.title and w.app.lower() in WEB_BROWSERS]
    shown += [(m.app, m.title) for m in playing]
    return {("web", history.canonical(row["url"])) for row in store.web_tabs(key)
            if row["url"] and any(app == row["app"] and history.same_title(title, row["title"])
                                  for app, title in shown)}


def open_items(cfg, windows) -> tuple[set, set, set]:
    """지금 열린 (항목, 실행 중인 프로그램, 제목 첫 부분)."""
    visible = visible_windows(windows, cfg)
    items = {item_of(w.app, name) for w, name in visible}
    apps = {w.app.lower() for w, _ in visible}
    heads = {segments(w.title)[0].casefold() for w, _ in visible if w.title}
    return items, apps, heads


def is_open(item, opened) -> bool:
    items, apps, heads = opened
    kind, value = item
    if kind == "program":
        return value in apps
    # 확장자를 숨기는 프로그램은 "report - Word" 처럼 보인다.
    return item in items or (kind == "file" and os.path.splitext(value)[0] in heads)


def open_one(store, cfg, kind, value, windows, opener) -> bool:
    """파일, 프로그램, 사이트 하나. 사이트는 브라우저만 켠다. 열지 못하면 False."""
    if has_excluded_word(value, cfg.exclude_words):
        return False
    if kind == "file":
        path = store.file_paths().get(value)
        ok = bool(path) and os.path.splitext(path)[1].lower() in _OPENABLE
    else:
        apps = [value] if kind == "program" else [
            w["app"] for w in store.spans_between(_FIRST, _LAST)[::-1]
            if w["app"] in WEB_BROWSERS and value in (w["title"] or "")]
        path = next(filter(None, map(store.exe_path, apps)), None)
        ok = bool(path) and path.lower().endswith(".exe")
    if not ok or has_excluded_word(path, cfg.exclude_words):
        return False
    item = ("file", value) if kind == "file" else ("program", os.path.basename(path).lower())
    if is_open(item, open_items(cfg, windows)):
        return False
    opener(path)
    return True


def launch(store, cfg, key, now, open_windows, opener, source="start", only=None,
           until=None, playing=(), guess=None) -> int:
    """key 의 작업 환경을 열고 기록한다. only 가 있으면 그 항목들만 연다.

    guess(env) -> (env, 추정한 항목): 배운 것이 없을 때 채운다.
    until: 주소를 고를 작업 구간의 끝. playing: 재생 중인 MediaSession (이미 열린 것으로 본다).
    """
    env_remove.update(store, key, now)
    previous = environment.last_session(store, key, now)
    env = environment.build(store, key, until or now, cfg.interval_sec)
    env, guessed = guess(env) if guess else (env, set())
    opened = open_items(cfg, open_windows)
    opened[0].update(open_web_items(store, cfg, key, open_windows, playing))
    companions = {("program", app) for app, _ in env.programs if app not in env.used}
    if env.sound_url:
        companions.add(("web", env.sound_url))
    session.start(store, key, now)  # 이어하기 수락도 "시작"과 같다

    rows = [("already_open", item, "companion" if item in companions else "")
            for item in sorted(opened[0])]
    # 파일 창만 있는 프로그램도 작업 동반이면 "이미 열려 있음"이다.
    rows += [("already_open", item, "companion") for item in sorted(companions - opened[0])
             if is_open(item, opened)]
    for item, target in targets(store, cfg, env, key):
        if only is not None and item not in only:
            continue
        if is_open(item, opened):
            if item not in opened[0] and item not in companions:
                rows.append(("already_open", item, ""))
            continue
        try:
            opener(*target) if item[0] == "web" else opener(target)
            result = "ok"
        except Exception:  # 하나가 실패해도 나머지는 연다
            result = "failed"
        rows.append(("ours", item, result))
    rows += [("all_previous", item, "") for item in previous]
    number = store.add_launch(now, source, key, rows)
    store.add_guessed(number, [item for kind, item, result in rows
                               if kind == "ours" and result == "ok" and item in guessed])
    return number
