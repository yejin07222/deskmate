"""요구사항 39 — 새 화면 (PLAN.md "화면 다시 만들기" ①). 가짜 데이터만, 서버는 띄우지 않는다.

약속:
- web.App(..., llm_on=bool|None, config_path=Path)
- GET /settings, /wipe, /help/hotkeys, /help/records, /help/about, /state, /font
- POST /done, /undo (key), /pause (on), /config, /wipe (confirm=1)
- tray.Controls.icon() -> "tray_rec" | "tray_pause" | "tray_study"
- appwindow.show(url, title, focus=, edge=, run=, fallback=)
- protocol.register(registry, pythonw, script) / unregister(registry) / url(registry, page_url)
  registry: set(key, name, value), delete(key), get(key, name)   (HKCU 아래 경로)
"""
import base64
import hashlib
import re
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlencode

import pytest

from conftest import ROOT, T0
from stage3 import Opener, add_todo, start, started
from stage5 import seed_activity, seed_routine, seed_suggestion


@pytest.fixture
def opener():
    return Opener()


@pytest.fixture
def config_path(tmp_path):
    return tmp_path / "config.toml"


@pytest.fixture
def app(cfg, store, clock, opener, config_path):
    from deskmate import web

    return web.App(store, cfg, clock, opener, lambda: (), llm_on=True, config_path=config_path)


def request(app, method="GET", route="/", **form):
    headers = {"Host": f"127.0.0.1:{app.cfg.web_port}"}
    return app.handle(method, route, headers, urlencode(form).encode())


def page(app, route="/"):
    status, _, body = request(app, route=route)
    assert status == 200, route
    return body.decode("utf-8")


def post(app, route, **form):
    return request(app, "POST", route, **{"token": app.token, **form})[0]


def top(text):
    return re.search(r'<section id="top".*?</section>', text, re.S)[0]


def row(text, title):
    return next(r for r in re.findall(r'<li class="todo.*?</li>', text, re.S) if title in r)


def titles(text):
    return re.findall(r'<span class="title">(.*?)</span>', text)


def test_header(app):
    text = page(app)
    header = re.search(r"<header>.*?</header>", text, re.S)[0]
    assert "DeskMate" in header and 'href="/settings"' in header and "⚙" in header


def test_idle_top(app, store, clock):
    """U-1"""
    key = add_todo(store)
    seed_activity(store, clock.now() - timedelta(hours=1), 91, "task", key)
    seed_activity(store, clock.now(), 5, "rest")
    box = top(page(app))
    assert "지금 하는 일 없음" in box and "00:00:00" in box and "쉬는 중" in box
    assert "오늘 1:31 · 이번 주 1:31" in box


def test_working_top(app, store, clock):
    """U-1"""
    start(store, add_todo(store), clock)
    clock.advance(11 * 60 + 1)
    box = top(page(app))
    assert re.search(r'id="timer" data-sec="661">00:11:01<', box)
    assert ">끝내기</button>" in box and "자동" not in box
    store.set_state("session_auto", "1")
    assert "자동으로 시작됨" in top(page(app))


def test_check_and_uncheck(app, store, clock):
    """U-0"""
    from deskmate import todos

    key = add_todo(store, "가짜 체크할 일")
    add_todo(store, "가짜 남는 일")
    start(store, key, clock)
    assert post(app, "/done", key=key) == 303
    assert started(store) is None
    assert [t.done for t in todos.list_todos(store, include_done=True, now=clock.now())
            if t.key == key] == [True]
    text = page(app)
    done = row(text, "가짜 체크할 일")
    assert "완료 해제" in done and ">시작</button>" not in done
    assert titles(text) == ["가짜 체크할 일", "가짜 남는 일"]  # 체크한 일은 "오늘" 칸

    assert post(app, "/undo", key=key) == 303
    assert ">시작</button>" in row(page(app), "가짜 체크할 일")

    post(app, "/done", key=key)
    clock.advance(86400)
    assert "가짜 체크할 일" not in page(app)


@pytest.mark.parametrize("route", ["/done", "/undo"])
def test_check_refused(app, store, route):
    """U-0"""
    from deskmate import todos

    key = add_todo(store)
    assert post(app, route, key=key, token="x") == 403
    assert post(app, route, key="my:999") == 404
    assert request(app, "GET", route)[0] >= 400
    assert store.done_marks() == {}


def test_rows_order_and_notes(app, store, clock):
    """U-2"""
    from deskmate import todos

    todos.add(store, "가짜 마감 없음")
    todos.add(store, "가짜 먼 일", due="2026-12-08T23:59")
    todos.add(store, "가짜 임박", due="2026-12-02T23:00")
    text = page(app)
    assert titles(text) == ["가짜 임박", "가짜 먼 일", "가짜 마감 없음"]
    assert "D-6" in row(text, "가짜 먼 일") and "urgent" not in row(text, "가짜 먼 일")
    assert "urgent" in row(text, "가짜 임박") and "D-day" in row(text, "가짜 임박")
    assert "직접 추가" not in row(text, "가짜 마감 없음")
    assert "아직 배운 창 없음" in row(text, "가짜 마감 없음")


def test_resume_row_first(app, store, clock):
    """U-2"""
    from deskmate import todos

    todos.add(store, "가짜 급한 일", due="2026-12-02T23:00")
    key = add_todo(store, "가짜 이어할 일")
    store.add_resume_offer(clock.now() - timedelta(minutes=10), key, clock.now())
    text = page(app)
    assert titles(text)[0] == "가짜 이어할 일"
    first = row(text, "가짜 이어할 일")
    assert "아까 하던 것" not in first and ">이어하기</button>" in first
    assert 'action="/resume"' in first and 'action="/start"' not in first


def test_buttons_not_lost(app, store, data_dir, clock):
    """U-3"""
    key = add_todo(store)
    add_todo(store, "가짜 다른 일")  # 하는 일 줄에는 [시작]이 없으므로 시작할 일이 하나 더 있어야 한다
    start(store, key, clock)
    seed_routine(data_dir)
    main, settings = page(app), page(app, "/settings")
    for action in ("/start", "/finish", "/add", "/quick", "/level", "/routine", "/done"):
        assert f'action="{action}"' in main, action
    assert 'name="study"' in main and 'name="course"' in main
    assert 'href="/"' in settings
    for link in ("/decisions", "/label", "/wipe", "/help/hotkeys", "/help/records",
                 "/help/about"):
        assert f'href="{link}"' in settings, link
    for action in ("/level", "/pause", "/config", "/routine"):
        assert f'action="{action}"' in settings, action


def test_question_in_top(app, store, data_dir, clock):
    """U-4"""
    key = add_todo(store)
    start(store, key, clock)
    seed_suggestion(data_dir, 7, clock.now(), target=key)
    box = top(page(app))
    assert "제안" in box and "가짜 문구" in box and ">지금 시작</button>" in box
    assert 'id="timer"' not in box and ">끝내기</button>" in box
    post(app, "/react", id=7, button="later")
    assert 'id="timer"' in top(page(app))


def test_state(app, store, data_dir, clock):
    """U-4"""
    key = add_todo(store, "가짜 비밀 제목")
    before = page(app, "/state")
    assert page(app, "/state") == before and "가짜" not in before
    seed_suggestion(data_dir, 7, clock.now(), target=key)
    assert page(app, "/state") != before


def test_policy_and_assets(app, store):
    """U-5"""
    _, headers, body = request(app)
    text, policy = body.decode("utf-8"), headers["Content-Security-Policy"]
    for tag, directive in (("script", "script-src"), ("style", "style-src")):
        (inner,) = re.findall(rf"<{tag}>(.*?)</{tag}>", text, re.S)
        digest = base64.b64encode(hashlib.sha256(inner.encode()).digest()).decode()
        assert f"{directive} 'sha256-{digest}'" in policy
    assert "unsafe" not in policy and "default-src 'none'" in policy
    assert "font-src 'self'" in policy and "connect-src 'self'" in policy
    assert " style=" not in text and "http://" not in text and "https://" not in text
    status, headers, font = request(app, route="/font")
    assert status == 200 and headers["Content-Type"].startswith("font/") and len(font) > 10000
    assert "SIL OPEN FONT LICENSE" in (ROOT / "assets/fonts/LICENSE.txt").read_text("utf-8").upper()


def test_pause(app, store):
    """U-6"""
    from deskmate import control

    assert post(app, "/pause", on="1", token="x") == 403
    assert post(app, "/pause", on="1") == 303 and control.is_paused(store)
    assert 'aria-checked="false"><span class="name">기록</span>' in page(app, "/settings") and "일시정지" in top(page(app))
    assert post(app, "/pause", on="0") == 303 and not control.is_paused(store)


def test_config_opens_in_notepad(app, opener, config_path):
    """U-6: 내용은 화면에 보이지 않는다."""
    assert post(app, "/config") == 404 and opener.opened == []
    config_path.write_text('exclude_words = ["비밀일기"]', encoding="utf-8")
    assert post(app, "/config", token="x") == 403
    assert post(app, "/config") == 303
    assert opener.opened == [str(config_path)]
    assert opener.programs[str(config_path)].lower().endswith("notepad.exe")
    assert "비밀일기" not in page(app, "/settings")


def test_settings_status_and_help(app, store, cfg):
    """U-6"""
    store.set_lms_state("synced", T0.isoformat())
    settings = page(app, "/settings")
    assert "12-02 10:00" in settings and "로컬 AI" in settings and "켜짐" in settings
    assert cfg.hotkey_pause in page(app, "/help/hotkeys")
    assert "창 제목" in page(app, "/help/records")
    about = page(app, "/help/about")
    assert "버전" in about and "Neo둥근모" in about and "Open Font License" in about


def test_wipe_needs_confirm(app, store, clock):
    """U-6"""
    key = add_todo(store)
    seed_activity(store, clock.now(), 1, "task", key)
    assert "<form" in page(app, "/wipe")
    assert store.task_ticks(key, clock.now())
    assert post(app, "/wipe") == 400
    assert post(app, "/wipe", confirm="1", token="x") == 403
    assert store.task_ticks(key, clock.now())
    assert post(app, "/wipe", confirm="1") == 303
    assert not store.task_ticks(key, clock.now()) and len(store.tasks()) == 1


@pytest.mark.parametrize("route", ["/settings", "/state", "/font", "/wipe", "/help/about"])
def test_host_checked(app, route):
    """U-6"""
    assert app.handle("GET", route, {"Host": "evil.example.org"}, b"")[0] == 403


def test_tray_icon(store, clock):
    """U-7"""
    from deskmate import control, tray

    controls = tray.Controls(store, clock, None)
    assert controls.icon() == "tray_rec"
    control.set_hand_study(store, True)
    assert controls.icon() == "tray_study"
    control.set_paused(store, True, clock.now())
    assert controls.icon() == "tray_pause"
    for name in ("tray_rec", "tray_study", "tray_pause"):
        assert (ROOT / "assets/icons" / f"{name}.ico").is_file()


@pytest.mark.parametrize("found, edge, expected", [
    (True, r"C:\Fake\msedge.exe", []),
    (False, r"C:\Fake\msedge.exe",
     [("run", [r"C:\Fake\msedge.exe", "--app=http://x/", "--window-size=360,600"])]),
    (False, None, [("fallback", "http://x/")]),
])
def test_app_window(found, edge, expected):
    """U-8"""
    from deskmate import appwindow

    calls = []
    appwindow.show("http://x/", "가짜 제목", focus=lambda title: found, edge=lambda: edge,
                   run=lambda argv: calls.append(("run", argv)),
                   fallback=lambda url: calls.append(("fallback", url)))
    assert calls == expected


class Registry:
    def __init__(self):
        self.values = {}

    def set(self, key, name, value):
        self.values[key, name] = value

    def get(self, key, name):
        return self.values.get((key, name))

    def delete(self, key):
        self.values = {k: v for k, v in self.values.items()
                       if k[0] != key and not k[0].startswith(key + "\\")}


def test_protocol():
    """U-9"""
    from deskmate import protocol

    registry = Registry()
    assert protocol.url(registry, "http://page/") == "http://page/"
    protocol.register(registry, r"C:\Fake\pythonw.exe", r"C:\Fake\open_window.pyw")
    assert all(key.startswith(r"Software\Classes\deskmate") for key, _ in registry.values)
    command = registry.get(r"Software\Classes\deskmate\shell\open\command", "")
    assert command == r'"C:\Fake\pythonw.exe" "C:\Fake\open_window.pyw"' and "%1" not in command
    assert protocol.url(registry, "http://page/") == "deskmate://open"
    protocol.unregister(registry)
    assert registry.values == {}


@pytest.mark.parametrize("command, registered", [("install-autostart", True),
                                                 ("uninstall-autostart", False)])
def test_autostart_registers(monkeypatch, command, registered):
    """U-9"""
    from types import SimpleNamespace

    from deskmate import __main__, autostart, protocol

    done = SimpleNamespace(stdout="", stderr="", returncode=0)
    registry = Registry()
    if not registered:
        protocol.register(registry, "p", "s")
    monkeypatch.setattr(autostart, "install_autostart", lambda: done)
    monkeypatch.setattr(autostart, "uninstall_autostart", lambda: done)
    monkeypatch.setattr(protocol, "Registry", lambda: registry)
    assert __main__.main([command]) == 0
    assert bool(registry.values) is registered
