"""작은 창 열기 (PLAN.md ③ W-1). 가짜 창 열기만."""
import pytest

from test_edit import page, post, request


@pytest.fixture
def opened():
    return []


@pytest.fixture
def app(cfg, store, clock, opened):
    from deskmate import web
    from stage3 import Opener

    return web.App(store, cfg, clock, Opener(), lambda: (),
                   open_window=lambda url, title: opened.append((url, title)))


def test_footer_and_open(app, cfg, opened):
    text = page(app)
    assert ">캘린더</button>" in text and ">스크린타임</button>" in text
    base = f"http://127.0.0.1:{cfg.web_port}"
    assert post(app, "/window", page="calendar") == 303
    assert post(app, "/window", page="screentime") == 303
    assert opened == [(f"{base}/calendar", "DeskMate 캘린더"),
                      (f"{base}/screentime", "DeskMate 스크린타임")]


@pytest.mark.parametrize("change, status", [({"page": "x"}, 400), ({"token": "x"}, 403)])
def test_refused(app, opened, change, status):
    assert post(app, "/window", **{"page": "calendar", **change}) == status
    assert opened == []


def test_without_opener_stays_in_window(app):
    app.open_window = None
    status, headers, _ = request(app, "POST", "/window", token=app.token, page="calendar")
    assert status == 303 and headers["Location"] == "/calendar"


@pytest.mark.parametrize("title, own", [
    ("DeskMate 캘린더", True), ("DeskMate 스크린타임", True),
    ("DeskMate 캘린더 - Whale", True), ("DeskMate 스크린타임 외 페이지 2개 - Microsoft Edge", True),
    ("DeskMate 계획", False), ("DeskMate 캘린더 정리.txt - Whale", False)])
def test_own_window(title, own):
    from deskmate.windows import is_own_window

    assert is_own_window("msedge.exe", title) is own
