"""요구사항 39 일부 — 트레이 아이콘과 페이지 열기 단축키. 실제 아이콘, 단축키, 브라우저는 없다.

약속:
- tray.Controls(store, clock, open_page | None): menu() -> [(명령, 이름, 켜짐)], run(명령)
- tray.OPEN, tray.PAUSE
- __main__._hotkeys(cfg, store, clock, open_page | None) -> {단축키: 함수}
- winapi.TrayIcon(controls, on_error=).start() / .stop()
"""
import pytest

from conftest import T0, make_config


@pytest.fixture
def opened():
    return []


def _controls(store, clock, open_page):
    from deskmate import tray

    return tray.Controls(store, clock, open_page)


def test_menu_follows_pause_state(store, clock, opened):
    """T-A"""
    from deskmate import control, tray

    controls = _controls(store, clock, lambda: opened.append(1))
    assert controls.menu() == [(tray.OPEN, "할 일 열기", True), (tray.PAUSE, "일시정지", True)]

    controls.run(tray.PAUSE)
    assert control.is_paused(store)
    assert controls.menu()[1] == (tray.PAUSE, "다시 시작", True)

    controls.run(tray.PAUSE)
    assert not control.is_paused(store)
    assert opened == []


def test_open(store, clock, opened):
    """T-B"""
    from deskmate import tray

    _controls(store, clock, lambda: opened.append(1)).run(tray.OPEN)
    assert opened == [1]


def test_open_disabled_without_page(store, clock):
    """T-B"""
    from deskmate import tray

    controls = _controls(store, clock, None)
    assert controls.menu()[0] == (tray.OPEN, "할 일 열기", False)
    controls.run(tray.OPEN)


def test_hotkey_open_config(tmp_path):
    """T-C"""
    from deskmate.config import load_config
    from deskmate.winapi import parse_hotkey

    default = load_config(None).hotkey_open
    assert default == "ctrl+alt+shift+o"
    parse_hotkey(default)
    path = tmp_path / "config.toml"
    path.write_text('hotkey_open = "ctrl+alt+d"', encoding="utf-8")
    assert load_config(path).hotkey_open == "ctrl+alt+d"


def _hotkeys(cfg, store, clock, open_page):
    from deskmate import __main__

    return __main__._hotkeys(cfg, store, clock, open_page)


def test_hotkey_opens_page(data_dir, store, clock, opened):
    """T-C"""
    cfg = make_config(data_dir, hotkey_open="ctrl+alt+d")
    keys = _hotkeys(cfg, store, clock, lambda: opened.append(1))
    assert set(keys) == {cfg.hotkey_pause, cfg.hotkey_hand_study, "ctrl+alt+d"}
    keys["ctrl+alt+d"]()
    assert opened == [1]


@pytest.mark.parametrize("value, page", [("", True), ("ctrl+alt+d", False)])
def test_hotkey_not_registered(data_dir, store, clock, value, page):
    """T-C"""
    cfg = make_config(data_dir, hotkey_open=value)
    keys = _hotkeys(cfg, store, clock, (lambda: None) if page else None)
    assert set(keys) == {cfg.hotkey_pause, cfg.hotkey_hand_study}


def test_same_hotkey_keeps_pause(data_dir, store, clock, opened):
    """T-C: 겹치면 기존 기능이 우선."""
    from deskmate import control

    cfg = make_config(data_dir, hotkey_open="Ctrl+Alt+Shift+P")
    keys = _hotkeys(cfg, store, clock, lambda: opened.append(1))
    assert set(keys) == {cfg.hotkey_pause, cfg.hotkey_hand_study}
    keys[cfg.hotkey_pause]()
    assert control.is_paused(store) and opened == []


@pytest.mark.parametrize("server, broken", [(True, False), (False, False), (True, True)])
def test_run_shows_and_removes_icon(cfg, monkeypatch, server, broken):
    """T-D"""
    from deskmate import __main__, tray, winapi
    from deskmate.recorder import Recorder, SystemClock

    log = []

    class FakeServer:
        def shutdown(self):
            pass

        def server_close(self):
            pass

    class FakeHotkeys:
        def __init__(self, hotkeys, **kwargs):
            log.append(("hotkeys", len(hotkeys)))

        def start(self):
            pass

        def stop(self):
            pass

    class FakeTray:
        def __init__(self, controls, **kwargs):
            self.controls = controls

        def start(self):
            if broken:
                raise OSError("가짜 실패")
            enabled = {command: on for command, _, on in self.controls.menu()}
            log.append(("tray", enabled[tray.OPEN]))

        def stop(self):
            log.append(("removed",))

    monkeypatch.setattr(winapi, "acquire_single_instance", lambda name: True)
    monkeypatch.setattr(winapi, "HotkeyListener", FakeHotkeys)
    monkeypatch.setattr(winapi, "TrayIcon", FakeTray, raising=False)
    monkeypatch.setattr(__main__, "_start_web", lambda *args: FakeServer() if server else None)
    monkeypatch.setattr(Recorder, "run", lambda self, stop: log.append(("run",)) or 0)
    monkeypatch.setattr(SystemClock, "now", lambda self: T0)

    assert __main__._run(cfg) == 0

    assert ("run",) in log
    assert ("hotkeys", 3 if server else 2) in log
    if not broken:
        assert ("tray", server) in log
        assert log.index(("removed",)) > log.index(("run",))
