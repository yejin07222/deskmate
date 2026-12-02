"""요구사항 21 — "시작"이 작업 환경을 연다.

launcher.launch(store, cfg, key, now, open_windows, opener, source="start") -> launch id
opener(경로 또는 주소) 는 실패하면 OSError.
"""
import pytest

from conftest import make_config, run_ticks
from lms_fakes import BASE, seed_assignment, seed_course
from stage3 import Desk, Opener, add_todo, audio, show, start, started

URL = f"{BASE}/courses/1/assignments/11"


@pytest.fixture
def cfg(data_dir):
    return make_config(data_dir, lms_url=BASE)


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path / "desk")


def _work(desk, cfg, store, probe, clock, key, *fronts, sound=("spotify.exe",)):
    recorder = desk.recorder(cfg, store, probe, clock)
    start(store, key, clock)
    probe.audio = audio(*sound)
    for window in fronts:
        show(probe, window, desk.music)
        run_ticks(recorder, clock, 5)
    probe.audio = ()
    clock.advance(3600)


def _launch(cfg, store, clock, key, open_windows=(), opener=None):
    from deskmate import launcher

    opener = opener or Opener()
    launcher.launch(store, cfg, key, clock.now(), open_windows, opener)
    return opener


def _lms(data_dir, url=URL):
    seed_course(data_dir)
    seed_assignment(data_dir, 11, url=url)
    return "lms:11"


def test_opens_each_once(desk, cfg, data_dir, store, probe, clock):
    """21-A"""
    key = _lms(data_dir)
    _work(desk, cfg, store, probe, clock, key, desk.report, desk.notes)

    opened = _launch(cfg, store, clock, key).opened
    assert sorted(opened) == sorted(
        [desk.paths["report.docx"], desk.paths["notes.pdf"], desk.paths["spotify.exe"], URL])
    assert started(store) == key


def test_does_not_reopen_open_items(desk, cfg, store, probe, clock):
    """21-A"""
    key = add_todo(store)
    _work(desk, cfg, store, probe, clock, key, desk.report, desk.notes)

    opened = _launch(cfg, store, clock, key, (desk.report, desk.music)).opened
    assert opened == [desk.paths["notes.pdf"]]


def test_front_once_after_start_is_opened_background_is_not(desk, cfg, store, probe, clock):
    """20-E"""
    key = add_todo(store)
    recorder = desk.recorder(cfg, store, probe, clock)
    start(store, key, clock)
    show(probe, desk.report, desk.other)
    run_ticks(recorder, clock, 1)
    clock.advance(3600)

    assert _launch(cfg, store, clock, key).opened == [desk.paths["report.docx"]]


@pytest.mark.parametrize("name", ["run.exe", "run.bat", "run.cmd", "run.ps1", "run.py",
                                  "run.vbs", "run.lnk", "run.js"])
def test_never_opens_executables_or_scripts(desk, cfg, store, probe, clock, name):
    """21-B"""
    from conftest import T0
    from stage3 import fake_files

    path = fake_files(desk.paths["report.docx"] + ".d", name)[name]
    desk.recent.append((path, T0))
    key = add_todo(store)
    window = desk.window("winword.exe", f"{name} - Editor")
    _work(desk, cfg, store, probe, clock, key, window, sound=())

    assert _launch(cfg, store, clock, key).opened == []


@pytest.mark.parametrize("url", ["https://evil.example.org/courses/1/assignments/11",
                                 "http://canvas.example.com/courses/1/assignments/11",
                                 "file:///C:/x.exe"])
def test_never_opens_other_urls(cfg, data_dir, store, clock, url):
    """21-B"""
    key = _lms(data_dir, url=url)
    assert _launch(cfg, store, clock, key).opened == []


def test_one_failure_does_not_stop_others(desk, cfg, store, probe, clock):
    """21-B"""
    key = add_todo(store)
    _work(desk, cfg, store, probe, clock, key, desk.report, desk.notes)
    opener = Opener(failing={desk.paths["report.docx"]})

    _launch(cfg, store, clock, key, opener=opener)
    assert len(opener.opened) == 3
