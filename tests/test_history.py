"""요구사항 22 — 방문 기록에서 주소 찾기. 임시 폴더의 가짜 방문 기록만 읽는다."""
import sqlite3
import tempfile
from contextlib import closing
from datetime import timedelta

import pytest

from stage4 import Web, url


@pytest.fixture
def web(tmp_path, cfg, store, probe, clock):
    return Web(tmp_path / "web", cfg, store, probe, clock)


def _seen(web, title, app="whale.exe", minutes=1):
    web.start()
    web.tab(title, minutes, app)


@pytest.mark.parametrize("app", ["whale.exe", "chrome.exe"])
@pytest.mark.parametrize("front", ["가짜 문서", "(3) 가짜 문서"])
def test_matches_title_without_suffix_and_count(web, app, front):
    """22-B"""
    web.visit(url("a"), "가짜 문서")
    _seen(web, front, app)
    web.resolve()
    assert web.urls() == [url("a")]


def test_latest_visit_not_after_last_seen(web, clock):
    """22-B: 마지막으로 본 시각 +60초 이전의 가장 최근 방문."""
    web.visit(url("old"), "가짜 문서", clock.now() - timedelta(hours=2))
    web.visit(url("new"), "가짜 문서", clock.now() - timedelta(minutes=5))
    _seen(web, "가짜 문서")
    web.visit(url("later"), "가짜 문서", clock.now() + timedelta(minutes=10))
    web.resolve()
    assert web.urls() == [url("new")]


def test_visit_older_than_a_day_is_not_used(web, clock):
    """22-B"""
    web.visit(url("a"), "가짜 문서", clock.now() - timedelta(hours=25))
    _seen(web, "가짜 문서")
    web.resolve()
    assert web.urls() == [None]


def test_searches_every_profile(web, clock):
    """22-B"""
    web.visit(url("other"), "다른 문서")
    web.visit(url("a"), "가짜 문서", profile="Profile 1")
    _seen(web, "가짜 문서")
    web.resolve()
    assert web.urls() == [url("a")]


@pytest.mark.parametrize("case", ["no_folder", "no_match", "broken"])
def test_not_found_is_not_an_error(web, case):
    """22-B"""
    if case == "no_match":
        web.visit(url("a"), "다른 문서")
    elif case == "broken":
        (web.history / "Default").mkdir(parents=True)
        (web.history / "Default" / "History").write_bytes(b"not a database")
    _seen(web, "가짜 문서")
    web.resolve()
    assert web.urls() == [None]


def test_gives_up_after_three_tries(web):
    """22-B"""
    _seen(web, "가짜 문서")
    for _ in range(3):
        web.resolve()
    web.visit(url("a"), "가짜 문서", web.clock.now() - timedelta(seconds=30))
    web.resolve()
    assert web.urls() == [None]


def test_only_http_is_stored(web):
    web.visit("file:///C:/fake/page.html", "가짜 문서")
    _seen(web, "가짜 문서")
    web.resolve()
    assert all(address is None for address in web.urls())


def test_other_history_is_not_stored(web, data_dir):
    from conftest import db_bytes

    web.visit(url("unrelated-QQQ"), "안 본 문서-ZZZ")
    web.visit(url("a"), "가짜 문서")
    _seen(web, "가짜 문서")
    web.resolve()
    raw = db_bytes(data_dir)
    assert b"unrelated-QQQ" not in raw and "안 본 문서-ZZZ".encode() not in raw


@pytest.fixture
def temp_root(tmp_path, monkeypatch):
    root = tmp_path / "temp"
    root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(root))
    return root


@pytest.mark.parametrize("journal", ["delete", "wal"])
def test_reads_a_copy_of_a_locked_history(web, temp_root, journal):
    """22-C"""
    web.visit(url("other"), "다른 문서")
    path = web.history / "Default" / "History"
    _seen(web, "가짜 문서")
    with closing(sqlite3.connect(path, isolation_level=None)) as browser:
        if journal == "wal":
            browser.execute("PRAGMA journal_mode=WAL")
            browser.execute("PRAGMA wal_autocheckpoint=0")
        else:
            browser.execute("PRAGMA locking_mode=EXCLUSIVE")
        from stage4 import chrome_time

        browser.execute("INSERT INTO urls (id, url, title) VALUES (50, ?, '가짜 문서')", (url("a"),))
        browser.execute("INSERT INTO visits (url, visit_time) VALUES (50, ?)",
                        (chrome_time(web.clock.now() - timedelta(seconds=30)),))
        if journal == "delete":
            browser.execute("BEGIN EXCLUSIVE")
        before = path.read_bytes() if journal == "wal" else None
        web.resolve()
        if journal == "wal":
            assert path.read_bytes() == before
        else:
            browser.execute("ROLLBACK")

    assert web.urls() == [url("a")]
    assert list(temp_root.iterdir()) == []


def test_copy_is_removed_after_failure(web, temp_root):
    """22-C"""
    (web.history / "Default").mkdir(parents=True)
    (web.history / "Default" / "History").write_bytes(b"not a database")
    _seen(web, "가짜 문서")
    web.resolve()
    assert list(temp_root.iterdir()) == []


@pytest.mark.parametrize("raw, cleaned", [
    ("https://a.example.com/p#section", "https://a.example.com/p"),
    ("https://a.example.com/p?q=1#access_token=SECRET", "https://a.example.com/p?q=1"),
    ("https://a.example.com/p?Token=S&q=1", "https://a.example.com/p?q=1"),
    ("https://a.example.com/p?ACCESS_TOKEN=S", "https://a.example.com/p"),
    ("https://a.example.com/p?authkey=S&page=2", "https://a.example.com/p?page=2"),
    ("https://a.example.com/p?PHPSESSID=S", "https://a.example.com/p"),
    ("https://a.example.com/p?%74oken=S&q=1", "https://a.example.com/p?q=1"),
    ("https://a.example.com/p?code=S&key=S&sig=S&signature=S&auth=S&session=S&sid=S"
     "&password=S&state=S&ticket=S&q=1", "https://a.example.com/p?q=1"),
    ("https://user:SECRET@a.example.com/p?q=1", "https://a.example.com/p?q=1"),
    ("https://www.youtube.com/watch?v=abc123&list=PLfake",
     "https://www.youtube.com/watch?v=abc123&list=PLfake"),
    ("https://a.example.com/s?q=%EA%B0%80+b&page=3", "https://a.example.com/s?q=%EA%B0%80+b&page=3"),
])
def test_clean_url(raw, cleaned):
    """22-I"""
    from deskmate import history

    assert history.clean_url(raw) == cleaned


# 개인정보
def test_excluded_word_only_in_page_title_is_not_stored(tmp_path, data_dir, store, probe, clock):
    """22-F: 재생 제목과 주소는 깨끗하고 기록의 페이지 제목("제목 - YouTube")만 걸린다."""
    from conftest import db_bytes, make_config
    from deskmate.models import AudioSource, MediaSession
    from stage3 import show, win

    web = Web(tmp_path / "web", make_config(data_dir, exclude_words=("YouTube",)),
              store, probe, clock)
    web.visit(url("MARK-XYZZY"), "가짜 곡 - YouTube")
    web.start()
    probe.audio = (AudioSource("whale.exe", "창 제목 - Whale"),)
    probe.media = (MediaSession("whale.exe", "가짜 곡"),)
    show(probe, win("winword.exe", "report.docx - Word"))
    web.run(1)
    assert len(store.web_tabs()) == 1
    web.resolve()

    assert store.web_tabs() == []
    raw = db_bytes(data_dir)
    assert b"MARK-XYZZY" not in raw
    assert b"youtube" not in raw.lower()


def test_leftover_copies_are_removed_when_recorder_starts(web, temp_root):
    """22-C: 강제 종료로 남은 복사본은 기록기 시작 때 지운다. 다른 폴더는 둔다."""
    import threading

    left = temp_root / "deskmate-history-abc123"
    left.mkdir()
    (left / "History").write_bytes(b"fake")
    (left / "History-wal").write_bytes(b"fake")
    other = temp_root / "other-folder"
    other.mkdir()
    stop = threading.Event()
    stop.set()

    assert web.recorder.run(stop) == 0
    assert not left.exists()
    assert other.exists()


@pytest.mark.parametrize("address", [
    "http://127.0.0.1:8765/", "http://localhost:8765/", "http://LocalHost/todo",
    "http://127.0.0.1/", "https://id:pw@localhost:8765/?a=1"])
def test_own_address_is_not_stored(web, address):
    """22: DeskMate 자체 주소는 탭 주소로 남기지 않는다."""
    web.visit(address, "DeskMate 할 일")
    _seen(web, "DeskMate 할 일")
    web.resolve()
    assert web.store.web_tabs() == []


@pytest.mark.parametrize("address", [
    "https://localhost.example.com/page", "https://site.example.com/?next=http://127.0.0.1/"])
def test_address_that_only_mentions_localhost_is_stored(web, address):
    web.visit(address, "가짜 문서")
    _seen(web, "가짜 문서")
    web.resolve()
    assert web.urls() == [address]
