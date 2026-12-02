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


# 4단계 — 22-G, 22-J
@pytest.fixture
def web(tmp_path, cfg, store, probe, clock):
    from stage4 import Web

    return Web(tmp_path / "web", cfg, store, probe, clock)


def _web_launch(web, **kwargs):
    from stage4 import web_opened

    web.resolve()
    web.close()
    opener, _ = web.launch(**kwargs)
    return web_opened(opener), opener


@pytest.mark.parametrize("app", ["whale.exe", "chrome.exe"])
def test_web_opens_in_original_browser(web, app):
    """22-G"""
    from stage4 import url

    web.start()
    web.see("page", 2, app)
    opened, opener = _web_launch(web)
    assert opened == [url("page")]
    assert opener.programs[url("page")] == web.exe[app]


def test_web_top_five_over_one_minute_plus_one_sound_tab(web):
    """22-G: 결정 2"""
    from deskmate.models import AudioSource
    from stage4 import url

    web.start()
    web.visit(url("music"), "music")
    web.probe.audio = (AudioSource("whale.exe", "music - Whale"),)
    web.see("short", 0.5)
    web.see("p1", 1)
    web.probe.audio = ()
    for number in range(2, 7):
        web.see(f"p{number}", number)

    opened, _ = _web_launch(web)
    assert set(opened) == {url(n) for n in ("p2", "p3", "p4", "p5", "p6", "music")}
    assert len(opened) == 6


def test_web_time_is_summed_per_address(web):
    """22-G"""
    from stage4 import url

    web.start()
    web.see("page", 0.5)
    web.see("other", 0.25)
    web.tab("page", 0.5)
    assert _web_launch(web)[0] == [url("page")]


def test_web_only_last_session(web):
    """22-G: 30분 넘게 끊기면 다른 구간."""
    from stage4 import url

    web.start()
    web.see("old", 2)
    web.close()
    web.start()
    web.see("new", 2)
    assert _web_launch(web)[0] == [url("new")]


def test_web_youtube_keeps_v_list_and_latest_per_list(web):
    base = "https://www.youtube.com/watch"
    web.start()
    web.see("first", 3, address=f"{base}?v=aaa&list=PLfake&index=1&t=30s")
    web.see("second", 2, address=f"{base}?v=bbb&list=PLfake&index=2")
    assert _web_launch(web)[0] == [f"{base}?v=bbb&list=PLfake"]


def test_web_same_as_lms_url_is_opened_once(tmp_path, cfg, data_dir, store, probe, clock):
    from stage4 import Web

    web = Web(tmp_path / "web", cfg, store, probe, clock)
    web.key = _lms(data_dir)
    web.start()
    web.see("page", 2, address=URL)
    _, opener = _web_launch(web)
    assert opener.opened.count(URL) == 1


@pytest.mark.parametrize("bad", [
    "file:///C:/x.exe", "javascript:alert(1)", "chrome://settings", "whale://settings",
    "https://a.example.com/x y", 'https://a.example.com/"x', "https://a.example.com/'x",
    "https://a.example.com/x\n", "https:///nohost", "https://a.example.com/SecretApp"])
def test_web_never_opens_bad_values(tmp_path, data_dir, store, probe, clock, bad):
    """22-G: 저장된 값도 열기 직전에 다시 검사한다."""
    from lms_fakes import query
    from stage4 import Web

    cfg = make_config(data_dir, lms_url=BASE, exclude_words=("SecretApp",))
    web = Web(tmp_path / "web", cfg, store, probe, clock)
    web.start()
    web.see("page", 2)
    web.resolve()
    query(data_dir, "UPDATE web_tabs SET url = ?", (bad,))
    web.close()
    opener, _ = web.launch()
    assert bad not in opener.opened


def test_web_skips_tab_already_in_front(web):
    """22-G"""
    from stage4 import url, web_opened

    web.start()
    web.see("shown", 2)
    web.see("hidden", 2)
    web.resolve()
    web.close()
    opener, _ = web.launch((web.window("shown"),))

    assert web_opened(opener) == [url("hidden")]


def test_web_unresolved_tab_is_not_opened(web):
    web.start()
    web.tab("no history", 2)
    assert _web_launch(web)[0] == []


def test_web_page_resolves_before_opening(web, clock):
    """작업 환경과 열기: /start 전에 주소를 찾는다."""
    from urllib.parse import urlencode

    from deskmate import web as page
    from stage4 import url, web_opened

    web.start()
    web.see("page", 2)
    web.close()
    opener = Opener()
    app = page.App(web.store, web.cfg, clock, opener, lambda: (), resolve=web.resolve)
    app.handle("POST", "/start", {"Host": f"127.0.0.1:{web.cfg.web_port}"},
               urlencode({"token": app.token, "key": web.key}).encode())
    assert web_opened(opener) == [url("page")]


def test_web_skips_tab_that_is_playing(web):
    """22-G: 뒤 탭이라도 그 제목이 재생 중이면 다시 열지 않는다."""
    from deskmate import launcher
    from deskmate.models import MediaSession
    from stage4 import url, web_opened

    web.start()
    web.see("playing", 2)
    web.see("closed", 2)
    web.resolve()
    web.close()
    opener = Opener()
    number = launcher.launch(web.store, web.cfg, web.key, web.clock.now(), (), opener,
                             playing=(MediaSession("whale.exe", "playing"),))

    assert web_opened(opener) == [url("closed")]
    sets = {(r["set"], r["item"]) for r in web.store.launch_items(number) if r["kind"] == "web"}
    assert ("already_open", url("playing")) in sets and ("ours", url("playing")) not in sets


def test_web_page_passes_playing_titles(web, clock):
    from urllib.parse import urlencode

    from deskmate import web as page
    from deskmate.models import MediaSession
    from stage4 import web_opened

    web.start()
    web.see("playing", 2)
    web.close()
    opener = Opener()
    app = page.App(web.store, web.cfg, clock, opener, lambda: (), resolve=web.resolve,
                   playing=lambda: (MediaSession("whale.exe", "playing"),))
    app.handle("POST", "/start", {"Host": f"127.0.0.1:{web.cfg.web_port}"},
               urlencode({"token": app.token, "key": web.key}).encode())
    assert web_opened(opener) == []


# 주소를 열 브라우저는 작업 동반 프로그램으로 따로 켜지 않는다
def _sounding(web, app="whale.exe"):
    from deskmate.models import AudioSource

    web.probe.audio = (AudioSource(app, "page" + (" - Whale" if app == "whale.exe" else "")),)


def test_web_browser_with_addresses_is_not_started_separately(web):
    from stage4 import url

    web.start()
    _sounding(web)
    web.see("page", 2)
    _, opener = _web_launch(web)
    assert opener.opened == [url("page")]


def test_web_browser_without_address_is_started(web):
    web.start()
    _sounding(web)
    web.tab("no history", 2)
    _, opener = _web_launch(web)
    assert opener.opened == [web.exe["whale.exe"]]


def test_web_other_browser_without_address_is_still_started(web):
    from deskmate.models import AudioSource
    from stage4 import url

    web.start()
    web.probe.audio = (AudioSource("chrome.exe", "no history - Google Chrome"),)
    web.tab("no history", 2, "chrome.exe")
    web.probe.audio = ()
    web.see("page", 2)
    _, opener = _web_launch(web)
    assert sorted(opener.opened) == sorted([web.exe["chrome.exe"], url("page")])
