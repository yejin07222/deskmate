"""요구사항 21, 39 — "시작" 결과, 지금 하는 일, 끝내기, 공부 모드 끄기.

POST /finish    : token, key
POST /study_off : token
"""
import base64
import hashlib
import re
from urllib.parse import urlencode

import pytest

from conftest import run_ticks
from stage3 import Desk, Opener, add_todo, show, start, started

FIRST = "처음이라 열 게 없어요. 이제부터 기억할게요"


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path / "desk")


@pytest.fixture
def opener():
    return Opener()


@pytest.fixture
def windows():
    return []


@pytest.fixture
def app(cfg, store, clock, opener, windows):
    from deskmate import web

    return web.App(store, cfg, clock, opener, lambda: tuple(windows))


def request(app, method="GET", route="/", **form):
    headers = {"Host": f"127.0.0.1:{app.cfg.web_port}"}
    return app.handle(method, route, headers, urlencode(form).encode())


def post(app, route, **form):
    status, _, body = request(app, "POST", route, **{"token": app.token, **form})
    return status, body.decode("utf-8")


def page(app):
    return request(app)[2].decode("utf-8")


def worked(desk, cfg, store, probe, clock, title="가짜 보고서 작성"):
    """보고서를 열고 일한 기록이 있고, 한 시간 지난 할 일."""
    key = add_todo(store, title)
    start(store, key, clock)
    show(probe, desk.report)
    run_ticks(desk.recorder(cfg, store, probe, clock), clock, 3)
    clock.advance(3600)
    store.set_state("session_key", "")
    return key


@pytest.mark.parametrize("form, status, reason", [
    ({"token": "old"}, 403, "오래된 페이지"),
    ({"key": "my:999"}, 404, "목록에 없는 할 일"),
])
def test_refusal_says_why(app, store, form, status, reason):
    """N-1"""
    key = add_todo(store)
    got, body = post(app, "/start", **{"key": key, **form})
    assert got == status
    assert reason in body and 'href="/"' in body
    assert started(store) is None


def test_error_says_why_without_details(cfg, store, clock, data_dir):
    """N-1"""
    from conftest import db_bytes
    from deskmate import web

    def broken():
        raise RuntimeError("가짜비밀경로")

    app = web.App(store, cfg, clock, Opener(), broken)
    status, body = post(app, "/start", key=add_todo(store))
    assert status == 500
    assert "RuntimeError" in body and 'href="/"' in body and "가짜비밀경로" not in body
    assert [e.detail for e in store.events_between(clock.now(), clock.now(), "web_error")] \
        == ["RuntimeError"]
    assert "가짜비밀경로".encode() not in db_bytes(data_dir)


def test_now_working(app, store, clock):
    """N-2"""
    assert 'id="timer"' not in page(app)
    start(store, add_todo(store, "가짜 <b>과제"), clock)
    clock.advance(23 * 60 + 40)
    text = page(app)
    assert '<p class="now">가짜 &lt;b&gt;과제</p>' in text and "<b>과제" not in text
    assert re.search(r'id="timer" data-sec="1420">00:23:40<', text)
    assert ">끝내기</button>" in text
    assert text.index('id="timer"') < text.index('<ul id="todos">')


def test_script_allowed_by_hash(app, store, clock):
    """N-2"""
    start(store, add_todo(store), clock)
    _, headers, body = request(app)
    (script,) = re.findall(r"<script>(.*?)</script>", body.decode("utf-8"), re.S)
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    policy = headers["Content-Security-Policy"]
    assert f"script-src 'sha256-{digest}'" in policy
    assert "unsafe" not in policy and "default-src 'none'" in policy


def test_finish(app, store, clock):
    """N-3"""
    from deskmate import control, todos

    key = add_todo(store)
    start(store, key, clock)
    control.set_hand_study(store, True)
    assert post(app, "/finish", key=key)[0] == 303
    assert started(store) is None and not control.is_hand_study(store)
    assert [t.done for t in todos.list_todos(store, now=clock.now())] == [False]
    assert 'id="timer"' not in page(app)


@pytest.mark.parametrize("form, status", [({"key": "my:999"}, 409), ({"token": "x"}, 403)])
def test_finish_refused(app, store, clock, form, status):
    """N-3"""
    from deskmate import control

    key = add_todo(store)
    start(store, key, clock)
    control.set_hand_study(store, True)
    assert post(app, "/finish", **{"key": key, **form})[0] == status
    assert started(store) == key and control.is_hand_study(store)


def test_study_mode(app, store, clock):
    """N-4"""
    from deskmate import control

    assert "공부 모드 중" not in page(app)
    key = add_todo(store)
    start(store, key, clock)
    control.set_hand_study(store, True)
    text = page(app)
    assert "공부 모드 중" in text and ">끄기</button>" in text
    assert text.index("공부 모드 중") < text.index('<ul id="todos">')

    assert post(app, "/study_off", token="x")[0] == 403
    assert control.is_hand_study(store)
    assert post(app, "/study_off")[0] == 303
    assert not control.is_hand_study(store) and started(store) == key
    assert "공부 모드 중" not in page(app)


def test_notice_opened_once(app, desk, cfg, store, probe, clock, opener):
    """N-5"""
    key = worked(desk, cfg, store, probe, clock)
    assert post(app, "/start", key=key)[0] == 303
    assert opener.opened == [desk.paths["report.docx"]]
    assert "가짜 보고서 작성 시작! 파일 1개를 열었어요" in page(app)
    assert "시작!" not in page(app)


def test_notice_counts_kinds(app, store, monkeypatch):
    """N-5: 종류별 개수. 주소는 "페이지"로 센다."""
    from deskmate import launcher

    items = [("file", "a"), ("file", "b"), ("web", "u1"), ("web", "u2"), ("url", "u3")]
    monkeypatch.setattr(launcher, "targets", lambda *a: [
        (item, (item[1], None) if item[0] == "web" else item[1]) for item in items])
    post(app, "/start", key=add_todo(store, "가짜 일"))
    assert "가짜 일 시작! 파일 2개, 페이지 3개를 열었어요" in page(app)


def test_notice_failed(app, desk, cfg, store, probe, clock, opener):
    """N-5"""
    key = worked(desk, cfg, store, probe, clock)
    opener.failing.add(desk.paths["report.docx"])
    post(app, "/start", key=key)
    text = page(app)
    assert "1개는 열지 못했어요" in text and "열었어요" not in text and FIRST not in text


def test_notice_already_open(app, desk, cfg, store, probe, clock, windows):
    """N-5"""
    key = worked(desk, cfg, store, probe, clock)
    windows.append(desk.report)
    post(app, "/start", key=key)
    text = page(app)
    assert "필요한 건 이미 열려 있어요" in text and FIRST not in text


def test_notice_first_time_and_paused(app, store, clock):
    """N-5"""
    from deskmate import control

    key = add_todo(store)
    post(app, "/start", key=key)
    text = page(app)
    assert FIRST in text and "일시정지" not in text

    control.set_paused(store, True, clock.now())
    post(app, "/start", key=key)
    assert "일시정지" in page(app)


def test_current_row_marked(app, store, clock):
    """N-6"""
    add_todo(store, "다른 가짜 일")
    key = add_todo(store, "하는 가짜 일")
    assert "todo current" not in page(app)
    start(store, key, clock)
    text = page(app)
    (marked,) = re.findall(r'<li class="todo current">.*?</li>', text, re.S)
    assert "▶" in marked and "하는 가짜 일" in marked and "다른" not in marked
    assert text.count(">시작</button>") == 1 and "하는 중</button>" in marked
