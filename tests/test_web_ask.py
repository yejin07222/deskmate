"""18-답(페이지), 38 — 되묻기 버튼과 /decisions."""
from urllib.parse import urlencode

import pytest

from conftest import db_bytes
from stage3 import Opener, add_todo, front
from stage5 import Alerts, config, rows
from stage6 import APP, KEY, FakeSDK, choice, give_clue, make_recorder

TITLE = "<b>가짜</b> someone@example.com"


@pytest.fixture
def cfg(data_dir):
    return config(data_dir)


@pytest.fixture
def app(cfg, store, clock):
    from deskmate import web

    return web.App(store, cfg, clock, Opener(), lambda: ())


def request(app, method="GET", route="/", **form):
    headers = {"Host": f"127.0.0.1:{app.cfg.web_port}"}
    return app.handle(method, route, headers, urlencode(form).encode())


def page(app, route="/"):
    status, _, body = request(app, route=route)
    assert status == 200
    return body.decode("utf-8")


@pytest.fixture
def asked(cfg, store, probe, clock):
    """LLM 이 모르겠다고 한 뒤 되묻기를 보낸 상태."""
    from deskmate import coach

    add_todo(store)
    give_clue(store, clock, TITLE)
    sdk = FakeSDK(choice("unknown", "<i>모름</i>"))
    recorder = make_recorder(cfg, store, probe, clock, sdk)
    teller = coach.Coach(store, cfg, clock, notify=Alerts(), opener=Opener(),
                         judge=recorder.judge)
    front(probe, APP, TITLE)
    for _ in range(96):
        recorder.tick()
        teller.tick()
        clock.advance(5)
    (row,) = [r for r in store.suggestions() if r["kind"] == "classify"]
    return row["id"]


def test_shows_sanitized_title_and_buttons(app, asked):
    text = page(app)
    assert "&lt;b&gt;" in text and "<b>가짜" not in text
    assert "[이메일]" in text and "someone@" not in text
    for label in ("맞다", "아니다", "다른 할 일"):
        assert f">{label}</button>" in text


@pytest.mark.parametrize("button, picked, reaction", [
    ("yes", "", "accept"), ("no", "", "refuse"), ("other", "study", "correct")])
def test_post_answer(app, asked, data_dir, button, picked, reaction):
    status = request(app, "POST", "/react", token=app.token, id=asked, button=button,
                     choice=picked)[0]
    assert status in (200, 303)
    assert rows(data_dir, "suggestions", "reaction") == [(reaction,)]


@pytest.mark.parametrize("change", [{"token": "x"}, {"choice": "my:999"}, {"id": 999}])
def test_post_refused(app, asked, data_dir, change):
    form = {"token": app.token, "id": asked, "button": "other", "choice": "study", **change}
    assert request(app, "POST", "/react", **form)[0] >= 400
    assert rows(data_dir, "suggestions", "reaction") == [(None,)]


def test_decisions_page(app, asked, data_dir):
    text = page(app, "/decisions")
    assert "[이메일]" in text and "someone@" not in text  # 보낸 것
    assert "unknown" in text                              # 받은 것
    assert "&lt;i&gt;모름" in text                          # 이유
    assert "<i>모름" not in text and "<b>가짜" not in text
    assert KEY not in text and KEY.encode() not in db_bytes(data_dir)


def test_decisions_checks_host(app):
    assert app.handle("GET", "/decisions", {"Host": "evil.example.com"}, b"")[0] == 403


def test_error_detail_not_shown(app, cfg, store, probe, clock, data_dir):
    recorder = make_recorder(cfg, store, probe, clock, FakeSDK(RuntimeError("FAKE-ERROR-DETAIL")))
    front(probe, APP, "가짜 화면")
    for _ in range(66):
        recorder.tick()
        clock.advance(5)
    assert "FAKE-ERROR-DETAIL" not in page(app, "/decisions")
    assert b"FAKE-ERROR-DETAIL" not in db_bytes(data_dir)
