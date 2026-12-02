"""요구사항 22 — "시작"한 동안 본 탭 저장."""
import dataclasses

import pytest

from stage3 import audio, show, win
from stage4 import Web


@pytest.fixture
def web(tmp_path, cfg, store, probe, clock):
    return Web(tmp_path / "web", cfg, store, probe, clock)


def _titles(web):
    return [r["title"] for r in web.store.web_tabs()]


def _has(web, name):
    return any(t.startswith(name) for t in _titles(web))


@pytest.mark.parametrize("app", ["whale.exe", "chrome.exe"])
def test_front_tab_is_linked(web, app):
    """22-A"""
    web.start()
    web.tab("가짜 문서", 1, app)

    (row,) = web.store.web_tabs()
    assert (row["todo_key"], row["app"], row["kind"], row["ticks"], row["url"]) == (
        web.key, app, "front", 12, None)
    assert row["title"].startswith("가짜 문서")
    assert row["first_ts"] < row["last_ts"]


def test_other_browsers_and_programs_are_not_tabs(web):
    """22-A"""
    web.start()
    for app in ("msedge.exe", "winword.exe"):
        show(web.probe, win(app, "가짜 문서"))
        web.run(1)
    assert web.store.web_tabs() == []


def test_not_before_start(web):
    """22-A: 시작 전, 시작 없이 할 일 이름으로 분류된 탭."""
    web.tab("시작 전 문서", 1)
    web.tab("가짜 보고서 작성", 1)
    assert web.store.web_tabs() == []

    web.start()
    web.tab("시작 후 문서", 1)
    assert [t.split(" - ")[0] for t in _titles(web)] == ["시작 후 문서"]


@pytest.mark.parametrize("case", ["rest", "away", "paused", "excluded"])
def test_not_while_resting_away_paused_or_excluded(web, case):
    """22-A"""
    from deskmate import control
    from deskmate.models import AudioSource

    web.start()
    web.tab("작업 문서", 1)
    title = "다른 탭"
    if case == "rest":
        title = "Netflix"
    elif case == "away":
        web.probe.idle = 600.0
    elif case == "paused":
        control.set_paused(web.store, True, web.clock.now())
    else:  # 기록 제외 단어에 걸린 틱
        web.recorder.cfg = dataclasses.replace(web.cfg, exclude_words=("SecretApp",))
        web.probe.audio = (AudioSource("player.exe", "SecretApp"),)
    web.tab(title, 1)
    assert _has(web, "작업 문서") and not _has(web, title)


def test_playlist_opened_before_start_counts_when_seen(web):
    """결정 3: 본 시각 기준."""
    web.tab("가짜 플레이리스트", 1)
    web.start()
    web.tab("가짜 플레이리스트", 1)
    (row,) = web.store.web_tabs()
    assert row["ticks"] == 12


def test_sound_tab_uses_window_title_without_media(web):
    """22-A, 22-D"""
    from deskmate.models import AudioSource

    web.start()
    web.probe.audio = (AudioSource("whale.exe", "가짜 음악 - Whale"),)
    show(web.probe, win("winword.exe", "report.docx - Word"))
    web.run(1)

    (row,) = web.store.web_tabs()
    assert (row["app"], row["kind"], row["ticks"]) == ("whale.exe", "sound", 12)
    assert row["title"].startswith("가짜 음악")


def test_silent_browser_and_other_sound_are_not_sound_tabs(web):
    web.start()
    web.probe.audio = audio("spotify.exe")
    show(web.probe, win("winword.exe", "report.docx - Word"))
    web.run(1)
    assert web.store.web_tabs() == []


def test_excluded_app_browser_has_no_title_or_url(tmp_path, data_dir, store, probe, clock):
    from conftest import db_bytes, make_config

    cfg = make_config(data_dir, exclude_apps=("whale.exe",))
    web = Web(tmp_path / "web", cfg, store, probe, clock)
    web.start()
    web.see("제외앱문서-XYZZY", 1)
    web.resolve()
    assert all(r["url"] is None for r in store.web_tabs())
    assert "XYZZY".encode() not in db_bytes(data_dir)
