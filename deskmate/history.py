"""브라우저 방문 기록에서 본 탭의 주소 찾기 (요구사항 22).

원본은 열지 않고 임시 폴더에 복사해 읽은 뒤 지운다. 찾는 제목만 조회한다.
"""
import contextlib
import re
import shutil
import sqlite3
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, unquote_plus, urlsplit, urlunsplit

from .privacy import has_excluded_word
from .store import from_text

TEMP_PREFIX = "deskmate-history-"
MAX_TRIES = 3
VISIT_SLACK = timedelta(seconds=60)
MAX_AGE = timedelta(hours=24)

_SECRET_NAMES = ("token", "access_token", "code", "key", "sig", "signature", "auth",
                 "session", "sid", "password", "state", "ticket")
_OWN_HOSTS = ("127.0.0.1", "localhost")  # DeskMate 페이지
_YOUTUBE = ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com")
_SUFFIX = re.compile(r" - (?:Whale|Google Chrome)$")
_COUNT = re.compile(r"^\(\d+\+?\)\s*")
_EPOCH = datetime(1601, 1, 1, tzinfo=timezone.utc)
_QUERY = ("SELECT u.url, u.title, v.visit_time FROM urls u JOIN visits v ON v.url = u.id "
          "WHERE u.title IN ({}) AND v.visit_time BETWEEN ? AND ? "
          "ORDER BY v.visit_time DESC LIMIT 1")
_lock = threading.Lock()  # 기록기 워커와 "시작"이 동시에 부를 수 있다


def clean_url(url: str) -> str:
    """# 부분, 접속용 값으로 보이는 쿼리 항목, 아이디:비밀번호@ 를 지운다."""
    parts = urlsplit(url)
    kept = []
    for item in parts.query.split("&"):
        name = unquote_plus(item.partition("=")[0]).casefold()
        if item and not any(secret in name for secret in _SECRET_NAMES):
            kept.append(item)
    return urlunsplit((parts.scheme, parts.netloc.rpartition("@")[2], parts.path,
                       "&".join(kept), ""))


def page_title(title: str) -> str:
    """창 제목에서 브라우저 이름과 알림 수를 뗀다."""
    return _COUNT.sub("", _SUFFIX.sub("", title))


def canonical(url: str) -> str:
    """항목으로 비교할 주소. YouTube 는 v, list 만 남긴다."""
    try:
        parts = urlsplit(url)
        if parts.hostname not in _YOUTUBE:
            return url
    except ValueError:
        return url
    query = "&".join(i for i in parts.query.split("&") if i.partition("=")[0] in ("v", "list"))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))


def same_title(shown: str, saved: str) -> bool:
    """창 제목이나 재생 제목이 저장한 탭 제목과 같은지."""
    a, b = page_title(shown), page_title(saved)
    return a == b or b == f"{a} - YouTube" or a == f"{b} - YouTube"


def title_candidates(title: str, kind: str) -> tuple[str, ...]:
    name = page_title(title)
    return (name, f"{name} - YouTube") if kind == "sound" else (name,)


def _chrome_time(when: datetime) -> int:
    return (when - _EPOCH) // timedelta(microseconds=1)


@contextlib.contextmanager
def _copies(user_data_dirs):
    """각 프로필의 History 복사본에 연결한다. 끝나면 성공과 실패와 상관없이 지운다."""
    folder = tempfile.mkdtemp(prefix=TEMP_PREFIX)
    connections = []
    try:
        sources = [p for base in user_data_dirs for p in sorted(Path(base).glob("*/History"))]
        for number, source in enumerate(sources):
            target = Path(folder) / f"History{number}"
            try:
                shutil.copyfile(source, target)
                wal = source.with_name("History-wal")
                if wal.exists():
                    shutil.copyfile(wal, target.with_name(target.name + "-wal"))
                connections.append(sqlite3.connect(f"{target.as_uri()}?mode=ro", uri=True))
            except (OSError, sqlite3.Error):
                continue
        yield connections
    finally:
        for connection in connections:
            connection.close()
        shutil.rmtree(folder, ignore_errors=True)


def _find(connections, names, earliest, latest):
    """(주소, 페이지 제목). 여러 프로필 중 가장 최근 방문."""
    best = None
    sql = _QUERY.format(",".join("?" * len(names)))
    for connection in connections:
        try:
            row = connection.execute(
                sql, (*names, _chrome_time(earliest), _chrome_time(latest))).fetchone()
        except sqlite3.Error:
            continue
        if row and (best is None or row[2] > best[2]):
            best = row
    return best[:2] if best else None


def _excluded(texts, words) -> bool:
    return any(has_excluded_word(text, words) for text in texts)


def resolve(store, cfg, now):
    """주소 없는 web_tabs 행에 주소를 채운다. 제외 단어나 DeskMate 자체 주소면 행을 지운다."""
    if not cfg.browser_history_dirs:
        return
    with _lock:
        rows = store.unresolved_web_tabs(MAX_TRIES)
        if not rows:
            return
        with _copies(cfg.browser_history_dirs) as connections:
            for row in rows:
                found = _find(connections, title_candidates(row["title"], row["kind"]),
                              from_text(row["first_ts"]) - MAX_AGE,
                              from_text(row["last_ts"]) + VISIT_SLACK)
                url = None
                if found:
                    raw, title = found
                    # 지우기 전 주소를 검사한다.
                    if _excluded((raw, unquote(raw), unquote_plus(raw), title, row["title"]),
                                 cfg.exclude_words):
                        store.delete_web_tab(row["id"])
                        continue
                    try:
                        if urlsplit(raw).hostname in _OWN_HOSTS:
                            store.delete_web_tab(row["id"])
                            continue
                        if urlsplit(raw).scheme in ("http", "https"):
                            url = clean_url(raw)
                    except ValueError:
                        pass
                store.set_web_tab_url(row["id"], url)


def remove_leftovers():
    """강제 종료로 남은 복사본 폴더를 지운다."""
    for folder in Path(tempfile.gettempdir()).glob(TEMP_PREFIX + "*"):
        shutil.rmtree(folder, ignore_errors=True)
