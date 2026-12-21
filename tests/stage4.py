"""4단계 테스트 도구. 가짜 주소, 가짜 페이지 제목, 임시 폴더의 가짜 방문 기록만 쓴다.

테스트가 정하는 약속 (구현은 여기에 맞춘다):
- config.browser_history_dirs: "User Data" 폴더 목록. 그 아래 */History 를 읽는다.
- history.clean_url(주소) -> 지운 주소
- history.resolve(store, cfg, now): 주소 없는 web_tabs 행에 주소를 채운다 (제외 단어면 행 삭제)
- store.web_tabs() -> dict 목록 (PLAN.md 의 web_tabs 열)
- models.MediaSession(app, title): 재생 중인 브라우저. app 은 "chrome.exe" | "whale.exe"
- Sample.media: MediaSession 목록, Sample.media_error: 읽기 실패의 예외 종류 이름 (없으면 "")
- media.browser_of(앱 ID) -> "chrome.exe" | "whale.exe" | None
- media.MediaReader(read=() -> [(앱 ID, 재생 제목)], timeout_sec=, on_error=(예외)).sessions()
- opener(대상, 브라우저 실행 파일 경로 | None). 파일, 프로그램, LMS 주소는 지금처럼 opener(대상)
- web.App(..., resolve=() -> None): /start, /resume 에서 열기 전에 부른다
- 웹 항목은 ("web", 지운 주소)
"""
import dataclasses
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from conftest import T0, run_ticks
from stage3 import fake_files, show, start, win

MINUTE = 12  # 틱 수
SUFFIX = {"whale.exe": " - Whale", "chrome.exe": " - Google Chrome"}


def url(name):
    return f"https://site.example.com/{name}"


def chrome_time(when: datetime) -> int:
    """1601-01-01 UTC 기준 마이크로초."""
    delta = when - datetime(1601, 1, 1, tzinfo=timezone.utc)
    return (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds


def make_history(user_data, visits, profile="Default"):
    """visits: (주소, 페이지 제목, 방문 시각). History 파일 경로를 돌려준다."""
    folder = Path(user_data) / profile
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "History"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS urls(id INTEGER PRIMARY KEY, url TEXT, title TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS visits("
                   "id INTEGER PRIMARY KEY, url INTEGER, visit_time INTEGER)")
        for address, title, when in visits:
            number = db.execute("INSERT INTO urls (url, title) VALUES (?, ?)",
                                (address, title)).lastrowid
            db.execute("INSERT INTO visits (url, visit_time) VALUES (?, ?)",
                       (number, chrome_time(when)))
    return path


class Web:
    """가짜 브라우저와 방문 기록. tab() 으로 앞에 둔 탭을 정한다."""

    def __init__(self, folder, cfg, store, probe, clock, **extra):
        from deskmate.recorder import Recorder
        from stage3 import add_todo

        folder = Path(folder)
        self.store, self.probe, self.clock = store, probe, clock
        self.exe = fake_files(folder / "apps", "whale.exe", "chrome.exe", "spotify.exe")
        self.history = folder / "User Data"
        self.cfg = cfg
        self.recorder = Recorder(cfg, store, probe, clock, recent=lambda: [], **extra)
        self.key = add_todo(store)
        self.blank = win("explorer.exe", "바탕 화면")

    @property
    def history_cfg(self):
        return dataclasses.replace(self.cfg, browser_history_dirs=(str(self.history),))

    def window(self, title, app="whale.exe"):
        return win(app, title + SUFFIX[app], self.exe[app])

    def start(self):
        start(self.store, self.key, self.clock)

    def run(self, minutes):
        run_ticks(self.recorder, self.clock, round(minutes * MINUTE))

    def tab(self, title, minutes, app="whale.exe", *back):
        show(self.probe, self.window(title, app), *back)
        self.run(minutes)

    def visit(self, address, title, when=None, profile="Default"):
        make_history(self.history, [(address, title, when or self.clock.now())], profile)

    def see(self, name, minutes, app="whale.exe", address=None):
        """방문 기록에 남기고 그 탭을 앞에 둔다. 페이지 제목은 name."""
        self.visit(address or url(name), name)
        self.tab(name, minutes, app)

    def resolve(self):
        from deskmate import history

        history.resolve(self.store, self.history_cfg, self.clock.now())

    def urls(self):
        return [r["url"] for r in self.store.web_tabs()]

    def close(self, hours=1):
        """브라우저를 닫고 시간이 지난다."""
        show(self.probe, self.blank)
        self.probe.audio = ()
        self.clock.advance(3600 * hours)

    def launch(self, open_windows=(), opener=None):
        from deskmate import launcher
        from stage3 import Opener

        opener = opener or Opener()
        number = launcher.launch(self.store, self.cfg, self.key, self.clock.now(),
                                 open_windows, opener)
        return opener, number


def web_opened(opener):
    return [t for t in opener.opened if t.startswith("http")]
