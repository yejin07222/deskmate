"""요구사항 20 — 파일 이름을 "최근 파일" 경로와 잇는다 (20-B).

recent_files.match(name, [(경로, 수정 시각)]) -> 경로 | None
recent_files.search(name, [폴더]) -> 경로 | None
recent_files.read_recent(.lnk 폴더) -> [(경로, 수정 시각)]  (윈도우 전용)
"""
import os
import sys
from datetime import timedelta

import pytest

from conftest import T0

ENTRIES = [(r"C:\old\report.docx", T0),
           (r"C:\new\Report.docx", T0 + timedelta(days=1)),
           (r"C:\x\notes.pdf", T0)]


@pytest.mark.parametrize("name, path", [
    ("report.docx", r"C:\new\Report.docx"),
    ("notes", r"C:\x\notes.pdf"),
    ("notes.docx", None),
    ("missing.docx", None),
])
def test_match(name, path):
    from deskmate.recent_files import match

    assert match(name, ENTRIES) == path


def test_unknown_path_stays_listed_but_is_not_opened(tmp_path, cfg, store, probe, clock):
    from conftest import run_ticks
    from deskmate import environment, launcher
    from stage3 import Desk, Opener, add_todo, show, start

    desk = Desk(tmp_path / "desk")
    desk.recent = []  # search_folders 도 비어 있다 (make_config)
    key = add_todo(store)
    start(store, key, clock)
    show(probe, desk.report)
    run_ticks(desk.recorder(cfg, store, probe, clock), clock, 3)

    assert ("file", "report.docx") in environment.build(store, key).items
    opener = Opener()
    launcher.launch(store, cfg, key, clock.now(), (), opener)
    assert opener.opened == []


# 20-F — search_folders
def _file(path, mtime=1_700_000_000):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    os.utime(path, (mtime, mtime))
    return str(path)


def test_search_picks_newest_in_subfolders(tmp_path):
    from deskmate.recent_files import search

    _file(tmp_path / "a" / "report.docx")
    newest = _file(tmp_path / "b" / "deep" / "Report.docx", 1_800_000_000)
    _file(tmp_path / ".hidden" / "report.docx", 1_900_000_000)
    folders = [str(tmp_path / "없는 폴더"), str(tmp_path)]

    assert search("report.docx", folders) == newest
    assert search("report", folders) == newest
    assert search("missing.docx", folders) is None
    assert search("report.docx", []) is None


def _record_front(tmp_path, data_dir, store, probe, clock, recent, ticks=1):
    from conftest import make_config, run_ticks
    from deskmate import environment, launcher
    from deskmate.recorder import Recorder
    from stage3 import Opener, add_todo, show, start, win

    cfg = make_config(data_dir, search_folders=(str(tmp_path / "docs"),))
    key = add_todo(store)
    start(store, key, clock)
    show(probe, win("winword.exe", "report.docx - Word"))
    run_ticks(Recorder(cfg, store, probe, clock, recent=lambda: recent), clock, ticks)
    assert ("file", "report.docx") in environment.build(store, key).items
    opener = Opener()
    launcher.launch(store, cfg, key, clock.now(), (), opener)
    return opener.opened


@pytest.mark.parametrize("stale", [False, True])
def test_search_used_when_recent_has_nothing(tmp_path, data_dir, store, probe, clock, stale):
    """최근 항목에 없거나, 있어도 그 파일이 없으면 폴더에서 찾는다."""
    found = _file(tmp_path / "docs" / "report.docx")
    recent = [(str(tmp_path / "gone" / "report.docx"), T0)] if stale else []

    assert _record_front(tmp_path, data_dir, store, probe, clock, recent) == [found]


def test_recent_wins_over_search(tmp_path, data_dir, store, probe, clock):
    _file(tmp_path / "docs" / "report.docx", 1_900_000_000)
    used = _file(tmp_path / "elsewhere" / "report.docx")

    assert _record_front(tmp_path, data_dir, store, probe, clock, [(used, T0)]) == [used]


def test_same_name_searched_once(tmp_path, data_dir, store, probe, clock, monkeypatch):
    from deskmate import recent_files

    found = _file(tmp_path / "docs" / "report.docx")
    calls = []

    def fake_search(name, folders):
        calls.append(name)
        return found

    monkeypatch.setattr(recent_files, "search", fake_search)
    _record_front(tmp_path, data_dir, store, probe, clock, [], ticks=10)
    assert calls == ["report.docx"]


# 20-G — 실제 .lnk 읽기 (임시 폴더의 가짜 파일만)
@pytest.mark.windows
@pytest.mark.skipif(sys.platform != "win32", reason="윈도우 전용")
def test_read_recent_unicode_paths(tmp_path):
    import comtypes.client

    from deskmate.recent_files import read_recent

    links, targets = tmp_path / "recent", tmp_path / "files"
    links.mkdir()
    names = ["plain.docx", "가짜 과제 ✓.docx", "résumé 资料.docx"]
    paths = [_file(targets / name) for name in names]
    plain = _file(targets / "seed.txt")

    # WScript.Shell 은 유니코드 경로를 못 써서, 만든 뒤 Shell.Application 으로 바꾼다.
    maker = comtypes.client.CreateObject("WScript.Shell", dynamic=True)
    shell = comtypes.client.CreateObject("Shell.Application", dynamic=True)
    for number, path in enumerate(paths):
        shortcut = maker.CreateShortcut(str(links / f"{number}.lnk"))
        shortcut.TargetPath = plain
        shortcut.Save()
        link = shell.NameSpace(str(links)).ParseName(f"{number}.lnk").GetLink
        link.Path = path
        link.Save()

    found = [path for path, _ in read_recent(links)]
    assert len(found) == len(paths)
    for path in paths:
        assert any(os.path.samefile(path, other) for other in found), ascii(path)
