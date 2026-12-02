"""요구사항 22 — 재생 중인 제목(미디어 정보)과 대체 방식. 가짜 읽기 함수만 쓴다."""
import time

import pytest

from conftest import all_records, make_config, run_ticks
from lms_fakes import copy_project, run_cli
from stage3 import show, win
from stage4 import Web

UNAVAILABLE = "미디어 정보 사용 불가"


@pytest.fixture
def web(tmp_path, cfg, store, probe, clock):
    return Web(tmp_path / "web", cfg, store, probe, clock)


def _playing(web, *apps, media=()):
    from deskmate.models import AudioSource

    web.probe.audio = tuple(AudioSource(app, "창 제목 - Whale") for app in apps)
    web.probe.media = media
    show(web.probe, win("winword.exe", "report.docx - Word"))


def _session(app, title):
    from deskmate.models import MediaSession

    return MediaSession(app, title)


def _sound(web):
    return {r["app"]: r["title"] for r in web.store.web_tabs() if r["kind"] == "sound"}


def test_media_title_first_and_fallback_per_browser(web):
    """22-D"""
    web.start()
    _playing(web, "whale.exe", "chrome.exe", media=(_session("chrome.exe", "재생 중인 곡"),))
    web.run(1)

    sound = _sound(web)
    assert sound["chrome.exe"] == "재생 중인 곡"
    assert sound["whale.exe"].startswith("창 제목")


@pytest.mark.parametrize("app_id, browser", [
    ("whale.exe", "whale.exe"), ("Chrome", "chrome.exe"), ("chrome.exe", "chrome.exe"),
    ("Spotify.exe", None), ("MSEdge", None)])
def test_browser_of(app_id, browser):
    from deskmate import media

    assert media.browser_of(app_id) == browser


def test_reader_returns_browser_sessions_only():
    from deskmate import media

    reader = media.MediaReader(read=lambda: [("whale.exe", "곡"), ("Spotify.exe", "다른 곡")],
                               timeout_sec=1)
    assert [(s.app, s.title) for s in reader.sessions()] == [("whale.exe", "곡")]


def _missing():
    raise ImportError("winrt")


def _broken():
    raise OSError("가짜 오류 문구")


def _slow():
    time.sleep(3)
    return [("whale.exe", "늦은 곡")]


@pytest.mark.parametrize("read, kind", [(_missing, ImportError), (_broken, OSError),
                                        (_slow, TimeoutError)])
def test_reader_never_raises(read, kind):
    """22-E"""
    from deskmate import media

    errors = []
    reader = media.MediaReader(read=read, timeout_sec=0.2, on_error=errors.append)
    began = time.monotonic()
    assert tuple(reader.sessions()) == ()
    assert time.monotonic() - began < 2
    assert len(errors) == 1 and isinstance(errors[0], kind)


def _status(project):
    result = run_cli(project, "status")
    assert result.returncode == 0, result.stderr
    return result.stdout


@pytest.fixture
def project(tmp_path):
    return copy_project(tmp_path)


@pytest.fixture
def project_web(tmp_path, project, probe, clock):
    from deskmate.store import Store

    store = Store.open(project / "data")
    yield Web(tmp_path / "web", make_config(project / "data"), store, probe, clock)
    store.close()


def test_error_keeps_recording_and_shows_in_status(project, project_web, clock):
    """22-E"""
    from conftest import T0

    web = project_web
    web.probe.media_error = "ImportError"
    web.run(1)

    assert len(all_records(web.store)) == 12
    events = web.store.events_between(T0, clock.now(), "media_error")
    assert [e.detail for e in events] == ["ImportError"]
    assert f"{UNAVAILABLE} (창 제목 사용)" in _status(project)


def test_status_names_browser_without_session_until_it_appears(project, project_web):
    """22-E"""
    web = project_web
    _playing(web, "chrome.exe")
    web.run(2)
    (line,) = [x for x in _status(project).splitlines() if UNAVAILABLE in x]
    assert "chrome" in line.lower()

    _playing(web, "chrome.exe", media=(_session("chrome.exe", "곡"),))
    web.run(1)
    assert UNAVAILABLE not in _status(project)


def test_excluded_playing_title_excludes_tick(tmp_path, data_dir, store, probe, clock):
    """22-F, 46"""
    cfg = make_config(data_dir, exclude_words=("SecretApp",))
    web = Web(tmp_path / "web", cfg, store, probe, clock)
    web.start()
    _playing(web, "whale.exe", media=(_session("whale.exe", "SecretApp 곡"),))
    run_ticks(web.recorder, clock, 2)

    assert [r.reason for r in all_records(store)] == ["excluded"] * 2
    assert store.web_tabs() == []
