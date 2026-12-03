"""요구사항 33, 47, 49, 52 — 페이지의 제안 버튼, 관리 정도, 반복 일."""
from urllib.parse import urlencode

import pytest

from lms_fakes import query, seed_assignment, seed_course
from stage3 import Opener, add_todo, started
from stage5 import at, config, rows, seed_routine, seed_suggestion

BUTTONS = ("지금 시작", "30분 뒤에", "지금은 쉴래", "이건 공부 중이야", "오늘은 그만")


@pytest.fixture
def opener():
    return Opener()


@pytest.fixture
def app(cfg, store, clock, opener):
    from deskmate import web

    return web.App(store, cfg, clock, opener, lambda: ())


def request(app, method="GET", route="/", **form):
    headers = {"Host": f"127.0.0.1:{app.cfg.web_port}"}
    return app.handle(method, route, headers, urlencode(form).encode())


def page(app):
    return request(app)[2].decode("utf-8")


def post(app, route, **form):
    return request(app, "POST", route, **{"token": app.token, **form})[0]


def buttons(app):
    text = page(app)
    return [b for b in BUTTONS if f">{b}</button>" in text]


def suggest(data_dir, key, number=7, kind="next", **values):
    seed_suggestion(data_dir, number, at(9, 58), kind=kind, target=key, **values)


def reaction(data_dir):
    return rows(data_dir, "suggestions", "reaction, via")


def test_five_buttons(app, store, data_dir):
    suggest(data_dir, add_todo(store))
    assert buttons(app) == list(BUTTONS)


@pytest.mark.parametrize("values", [{"reaction": "refuse"}, {"number": 7, "old": True}])
def test_closed_suggestion_has_no_buttons(app, store, data_dir, values):
    key = add_todo(store)
    if values.get("old"):
        seed_suggestion(data_dir, 7, at(9, 40), target=key)
    else:
        suggest(data_dir, key, **values)
    assert buttons(app) == []


def test_start_button_starts_that_todo(app, store, data_dir):
    """52-D"""
    add_todo(store, "다른 가짜 일")
    key = add_todo(store)
    suggest(data_dir, key)
    assert post(app, "/react", id=7, button="start") in (200, 303)
    assert started(store) == key
    assert reaction(data_dir)[0][0] == "accept"


def test_rest_start_picks_nearest_due(app, store, data_dir):
    from deskmate import todos

    todos.add(store, "나중 가짜 일", due="2026-12-20T23:59")
    near = todos.add(store, "가까운 가짜 일", due="2026-12-05T23:59")
    seed_suggestion(data_dir, 7, at(9, 58), kind="rest", target=near, action="notify")
    post(app, "/react", id=7, button="start")
    assert started(store) == near


@pytest.mark.parametrize("button, expected", [
    ("later", "later"), ("rest", "refuse"), ("study", "correct"), ("stop", "refuse")])
def test_other_buttons(app, store, data_dir, opener, button, expected):
    suggest(data_dir, add_todo(store))
    assert post(app, "/react", id=7, button=button) in (200, 303)
    assert reaction(data_dir)[0][0] == expected
    assert opener.opened == [] and started(store) is None


@pytest.mark.parametrize("case", ["no_token", "wrong_token", "id", "button", "get",
                                  "answered", "expired"])
def test_refused(app, store, data_dir, opener, case):
    key = add_todo(store)
    ts = at(9, 40) if case == "expired" else at(9, 58)
    seed_suggestion(data_dir, 7, ts, target=key,
                    reaction="later" if case == "answered" else None)
    before = reaction(data_dir)
    form = {"token": app.token, "id": 7, "button": "start"}
    if case == "no_token":
        del form["token"]
    elif case == "wrong_token":
        form["token"] = "x"
    elif case == "id":
        form["id"] = 999
    elif case == "button":
        form["button"] = "format"

    status = request(app, "GET" if case == "get" else "POST", "/react", **form)[0]
    assert status >= 400
    assert reaction(data_dir) == before
    assert opener.opened == [] and started(store) is None


def test_list_start_counts_as_accept(app, store, data_dir):
    key = add_todo(store)
    suggest(data_dir, key)
    post(app, "/start", key=key)
    assert reaction(data_dir) == [("accept", "start")]


def test_submitted_hides_buttons(app, data_dir, store):
    """36"""
    seed_course(data_dir)
    seed_assignment(data_dir, 11)
    suggest(data_dir, "lms:11")
    assert buttons(app) == list(BUTTONS)
    query(data_dir, "UPDATE assignments SET submitted = 1")
    assert buttons(app) == []


def test_level(app, store, cfg):
    """49"""
    from deskmate import coach
    from deskmate.store import Store

    assert post(app, "/level", level="strict") in (200, 303)
    assert coach.level(store) == "strict"
    again = Store.open(cfg.data_dir)
    assert coach.level(again) == "strict"
    again.close()
    assert post(app, "/level", level="loud") >= 400
    assert post(app, "/level", token="x", level="quiet") == 403
    assert coach.level(store) == "strict"


def test_routine_answers(app, store, data_dir):
    """47-C"""
    seed_routine(data_dir, 1, value="<b>fake</b>.exe")
    seed_routine(data_dir, 2, value="other.exe")
    text = page(app)
    assert "&lt;b&gt;" in text and "<b>fake" not in text
    assert ">맞다</button>" in text and ">아니다</button>" in text

    post(app, "/routine", id=1, answer="yes")
    post(app, "/routine", id=2, answer="no")
    assert rows(data_dir, "routines", "answer, active")[0] == (1, 1)
    assert rows(data_dir, "routines", "answer")[1] == (0,)
    text = page(app)
    assert "other.exe" not in text
    settings = request(app, route="/settings")[2].decode("utf-8")
    assert "other.exe" not in settings and ">그만 챙기기</button>" in settings

    post(app, "/routine", id=1, answer="stop")
    assert rows(data_dir, "routines", "answer, active")[0] == (1, 0)


@pytest.mark.parametrize("form", [{"id": 99, "answer": "yes"}, {"id": 1, "answer": "maybe"},
                                  {"id": 1, "answer": "yes", "token": "x"}])
def test_routine_refused(app, data_dir, store, form):
    seed_routine(data_dir)
    assert post(app, "/routine", **form) >= 400
    assert rows(data_dir, "routines", "answer") == [(None,)]


def test_excluded_routine_hidden(store, data_dir, clock):
    from deskmate import web

    seed_routine(data_dir, value="비밀일기.exe")
    app = web.App(store, config(data_dir, exclude_words=("비밀일기",)), clock, Opener(),
                  lambda: ())
    assert "비밀일기" not in page(app)
