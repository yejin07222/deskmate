"""화면 표시 다듬기 (PLAN.md "표시 다듬기"). 가짜 과목 이름만 쓴다.

약속:
- web.short_course(name) -> str, web.PAGE_TITLE == "DeskMate", GET /favicon.ico
- windows.is_own_window(app, title) -> bool
- appwindow.show(..., resize=(title) -> None): 새로 열었을 때만 부른다
"""
import re
from datetime import timedelta
from urllib.parse import urlencode

import pytest

from conftest import ROOT
from stage3 import Opener, add_todo
from stage5 import seed_activity

LONG = "999R (가짜-학부)가짜과목개론(영강) (Introduction to Fake(II))-00분반"


@pytest.fixture
def app(cfg, store, clock):
    from deskmate import web

    return web.App(store, cfg, clock, Opener(), lambda: ())


def request(app, route="/"):
    return app.handle("GET", route, {"Host": f"127.0.0.1:{app.cfg.web_port}"},
                      urlencode({}).encode())


def page(app):
    return request(app)[2].decode("utf-8")


def row(text):
    return re.search(r'<li class="todo.*?</li>', text, re.S)[0]


def note(text):
    return re.sub(r"<[^>]+>", "", re.search(r'<span class="note">(.*?)</span>(?=<small|</summary>|<span '
                                             r'class="chips)', row(text), re.S)[1])


@pytest.mark.parametrize("name, short", [
    ("999R (가짜-학부)가짜과목개론-00분반", "가짜과목개론"),
    ("999R(가짜-학부) 가짜과목개론(영강)-02분반", "가짜과목개론"),
    ("가짜과목개론 (Introduction to Fake)", "가짜과목개론"),
    ("가짜과목개론(Fake & Test: Basics, 1)", "가짜과목개론"),
    (LONG, "가짜과목개론"),
    ("가짜과목(II)", "가짜과목(II)"),
    ("가짜과목(심화)", "가짜과목(심화)"),
    ("Fake Studies", "Fake Studies"),
    ("(영강)", "(영강)"),  # 다 떼면 남는 게 없을 때는 그대로
])
def test_short_course(name, short):
    from deskmate import web

    assert web.short_course(name) == short


def test_row_note(app, store):
    from deskmate import todos

    todos.add(store, "가짜 일", due="2026-12-08T23:59", course=LONG)
    text = page(app)
    assert note(text) == "D-6 · 가짜과목개론"
    assert "999R" not in re.sub(r'value="[^"]*"', "", text)
    assert ">가짜과목개론</option>" in text and f'value="{LONG}"' in text


@pytest.mark.parametrize("ticks, shown", [(0, False), (11, False), (12, True)])
def test_zero_totals_hidden(app, store, clock, ticks, shown):
    key = add_todo(store)
    if ticks:
        seed_activity(store, clock.now(), ticks / 12, "task", key)
    assert ("<small>" in row(page(app))) is shown


@pytest.mark.parametrize("category, words", [
    ("rest", "쉬는 중"), ("study", "공부 중"), ("away", "자리 비움"),
    ("task", "가짜 보고서 작성 하는 중인 것 같아요"), (None, "기록 제외"), ("none", "기록 없음")])
def test_idle_status(app, store, clock, category, words):
    key = add_todo(store)
    if category != "none":
        seed_activity(store, clock.now(), 1, category, key if category == "task" else None)
    box = re.search(r'<section id="top".*?</section>', page(app), re.S)[0]
    assert f"<p>{words}</p>" in box


def test_title_and_favicon(app):
    text = page(app)
    assert "<title>DeskMate</title>" in text
    assert '<link rel="icon" href="/favicon.ico">' in text
    status, headers, body = request(app, "/favicon.ico")
    assert status == 200 and headers["Content-Type"] == "image/x-icon"
    assert body == (ROOT / "assets/icons/tray_rec.ico").read_bytes()
    assert "img-src 'self'" in request(app)[1]["Content-Security-Policy"]


@pytest.mark.parametrize("app_name, title, own", [
    ("msedge.exe", "DeskMate", True),
    ("msedge.exe", "DeskMate - Microsoft​ Edge", True),
    ("msedge.exe", "DeskMate 외 페이지 2개 - 개인 - Microsoft​ Edge", True),
    ("whale.exe", "DeskMate - Whale", True),
    ("chrome.exe", "DeskMate - Chrome", True),
    ("code.exe", "DeskMate - Visual Studio Code", False),
    ("explorer.exe", "DeskMate", False),
    ("whale.exe", "DeskMate 설치 방법 - Whale", False),
    ("whale.exe", "deskmate - Whale", False),
])
def test_own_window(app_name, title, own):
    from deskmate import windows

    assert windows.is_own_window(app_name, title) is own


@pytest.mark.parametrize("found, edge, resized", [
    (True, "msedge.exe", []), (False, "msedge.exe", ["DeskMate"]), (False, None, [])])
def test_resize_only_new_app_window(found, edge, resized):
    from deskmate import appwindow

    calls = []
    appwindow.show("http://x/", "DeskMate", focus=lambda title: found, edge=lambda: edge,
                   run=lambda argv: None, fallback=lambda url: None, resize=calls.append)
    assert calls == resized
