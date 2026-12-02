"""작업 환경 열기와 열기 기록 (요구사항 21). "시작"과 이어하기가 함께 쓴다."""
import os
from urllib.parse import urlsplit

from . import environment, session
from .privacy import has_excluded_word
from .windows import DOCUMENT_EXTENSIONS, item_of, segments, visible_windows

_OPENABLE = {"." + e for e in DOCUMENT_EXTENSIONS}


def os_open(target: str):
    """윈도우의 연결 프로그램으로 연다. 실패하면 OSError."""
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


def targets(store, cfg, env) -> list[tuple]:
    """열 수 있는 (항목, 여는 대상). 경로를 모르거나 열면 안 되는 것은 빠진다."""
    def clean(path):
        return path and not has_excluded_word(path, cfg.exclude_words)

    result = [(("file", name), path) for name, path in env.files
              if clean(path) and os.path.splitext(path)[1].lower() in _OPENABLE]
    result += [(("program", app), path) for app, path in env.programs
               if clean(path) and path.lower().endswith(".exe")]
    if env.url and _safe_url(env.url, cfg.lms_url):
        result.append((("url", env.url), env.url))
    return result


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


def launch(store, cfg, key, now, open_windows, opener, source="start", only=None) -> int:
    """key 의 작업 환경을 열고 기록한다. only 가 있으면 그 항목들만 연다."""
    previous = environment.last_session(store, key, now)
    env = environment.build(store, key)
    opened = open_items(cfg, open_windows)
    companions = {("program", app) for app, _ in env.programs}
    if source == "start":  # 이어하기는 창만 다시 연다
        session.start(store, key, now)

    rows = [("already_open", item, "companion" if item in companions else "")
            for item in sorted(opened[0])]
    # 파일 창만 있는 프로그램도 작업 동반이면 "이미 열려 있음"이다.
    rows += [("already_open", item, "companion") for item in sorted(companions - opened[0])
             if is_open(item, opened)]
    for item, target in targets(store, cfg, env):
        if only is not None and item not in only:
            continue
        if is_open(item, opened):
            if item not in opened[0] and item not in companions:
                rows.append(("already_open", item, ""))
            continue
        try:
            opener(target)
            result = "ok"
        except Exception:  # 하나가 실패해도 나머지는 연다
            result = "failed"
        rows.append(("ours", item, result))
    rows += [("all_previous", item, "") for item in previous]
    return store.add_launch(now, source, key, rows)
