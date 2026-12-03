"""요구사항 21, 51 — 로컬 페이지. 실제로 접속하지 않고 처리 함수를 부른다.

web.App(store, cfg, clock, opener, list_windows)  .token
App.handle(method, path, headers, body) -> (상태 코드, 헤더, 본문 bytes)
POST /start, /resume : token, key (urlencoded)
web.make_server(app, port) -> HTTPServer
"""
from urllib.parse import urlencode

import pytest

from conftest import run_ticks
from stage3 import Desk, Opener, add_todo, show, start, started


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path / "desk")


@pytest.fixture
def opener():
    return Opener()


@pytest.fixture
def app(cfg, store, clock, opener):
    from deskmate import web

    return web.App(store, cfg, clock, opener, lambda: ())


def _host(cfg):
    return {"Host": f"127.0.0.1:{cfg.web_port}"}


def _request(app, cfg, method="GET", route="/", headers=None, **form):
    return app.handle(method, route, _host(cfg) if headers is None else headers,
                      urlencode(form).encode())


def _worked(desk, cfg, store, probe, clock, title="가짜 보고서 작성"):
    key = add_todo(store, title)
    start(store, key, clock)
    show(probe, desk.report)
    run_ticks(desk.recorder(cfg, store, probe, clock), clock, 3)
    clock.advance(3600)
    return key


def test_page_lists_open_todos_with_escaping(app, cfg, store, clock):
    """21-C"""
    from deskmate import todos

    add_todo(store, "가짜 <script>x</script> 과제")
    add_todo(store, "가짜 실험 정리")
    finished = add_todo(store, "끝낸 가짜 일")
    todos.set_done(store, finished, True, clock.now())

    status, _, body = _request(app, cfg)
    page = body.decode("utf-8")
    assert status == 200
    assert "&lt;script&gt;" in page and "<script>x" not in page
    assert "가짜 실험 정리" in page
    # 오늘 체크한 일은 [시작] 없이 체크된 줄로만 남는다.
    done = page[page.index("끝낸 가짜 일"):].split("</li>")[0]
    assert "완료 해제" in page and ">시작</button>" not in done
    assert page.count(">시작</button>") == 2


@pytest.mark.parametrize("path", ["/start", "/resume"])
def test_post_opens(app, cfg, desk, store, probe, clock, opener, path):
    """21-D, 51-B"""
    key = _worked(desk, cfg, store, probe, clock)
    status, _, _ = _request(app, cfg, "POST", path, token=app.token, key=key,
                            path="C:\\x.docx", url="https://evil.example.org")
    assert status in (200, 303)
    assert opener.opened == [desk.paths["report.docx"]]


@pytest.mark.parametrize("path", ["/start", "/resume"])
@pytest.mark.parametrize("case", ["no_token", "wrong_token", "get", "host", "no_host", "key"])
def test_refused(app, cfg, desk, store, probe, clock, opener, path, case):
    """21-D"""
    key = _worked(desk, cfg, store, probe, clock)
    form = {"token": app.token, "key": key}
    method, headers, target = "POST", None, path
    if case == "no_token":
        del form["token"]
    elif case == "wrong_token":
        form["token"] = "x"
    elif case == "get":
        method, target = "GET", f"{path}?{urlencode(form)}"
    elif case == "host":
        headers = {"Host": f"evil.example.org:{cfg.web_port}"}
    elif case == "no_host":
        headers = {}
    else:
        form["key"] = desk.paths["report.docx"]
    before = started(store)

    _request(app, cfg, method, target, headers, **form)
    assert opener.opened == []
    assert started(store) == before


def test_get_page_opens_nothing(app, cfg, desk, store, probe, clock, opener):
    """21-D, 51-B"""
    _worked(desk, cfg, store, probe, clock)
    _request(app, cfg)
    assert opener.opened == []


def test_binds_loopback_only(app):
    """21-D"""
    from deskmate import web

    server = web.make_server(app, 0)
    try:
        assert server.server_address[0] == "127.0.0.1"
    finally:
        server.server_close()
