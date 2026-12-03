"""요구사항 13, 39 — 페이지에서 할 일 추가, "그냥 공부 시작".

POST /add   : token, title, date, time, course  (title 외에는 비울 수 있다)
POST /quick : token, title, study ("1" 이면 공부 모드도 켠다)
임시 할 일은 Todo.kind == "temp".
"""
from urllib.parse import urlencode

import pytest

from conftest import run_ticks
from lms_fakes import insert, query, seed_course
from stage3 import Desk, Opener, add_todo, show, started


@pytest.fixture
def opener():
    return Opener()


@pytest.fixture
def app(cfg, store, clock, opener):
    from deskmate import web

    return web.App(store, cfg, clock, opener, lambda: ())


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path / "desk")


def request(app, method="GET", route="/", **form):
    headers = {"Host": f"127.0.0.1:{app.cfg.web_port}"}
    return app.handle(method, route, headers, urlencode(form).encode())


def post(app, route, **form):
    return request(app, "POST", route, **{"token": app.token, **form})[0]


def page(app):
    return request(app)[2].decode("utf-8")


def listed(store, clock):
    from deskmate import todos

    return todos.list_todos(store, now=clock.now())


@pytest.mark.parametrize("form, due", [
    ({}, None),
    ({"date": "2026-12-10"}, "2026-12-10T23:59"),
    ({"date": "2026-12-10", "time": "14:30"}, "2026-12-10T14:30"),
])
def test_add(app, store, clock, form, due):
    """13-A"""
    assert post(app, "/add", title=" 가짜 새 일 ", **form) == 303
    (item,) = listed(store, clock)
    assert (item.title, item.course, item.kind) == ("가짜 새 일", None, "task")
    assert (item.due and item.due.strftime("%Y-%m-%dT%H:%M")) == due
    assert "가짜 새 일" in page(app)


def test_add_with_course(app, store, clock, data_dir):
    """13-A"""
    seed_course(data_dir, name="가짜과목A")
    assert post(app, "/add", title="가짜 새 일", course="가짜과목A") == 303
    assert listed(store, clock)[0].course == "가짜과목A"


@pytest.mark.parametrize("form", [
    {"title": "  "}, {}, {"title": "a", "date": "2026-13-40"},
    {"title": "a", "date": "내일"}, {"title": "a", "date": "2026-12-10", "time": "25:00"},
    {"title": "a", "time": "10:00"}, {"title": "a", "course": "없는과목"},
    {"title": "a", "token": "x"}, {"title": "a", "token": ""},
])
def test_add_refused(app, store, form):
    """13-B"""
    assert post(app, "/add", **form) >= 400
    assert store.tasks() == []


@pytest.mark.parametrize("route", ["/add", "/quick"])
def test_get_refused(app, store, route):
    """13-B, 39-C"""
    target = f"{route}?{urlencode({'token': app.token, 'title': 'a'})}"
    assert request(app, "GET", target)[0] >= 400
    assert store.tasks() == [] and started(store) is None


def test_course_choices(app, store, data_dir):
    """13-C"""
    seed_course(data_dir, name="가짜<b>과목")
    insert(data_dir, "courses", id=2, name="지난가짜과목", active=0)
    add_todo(store, course="직접가짜과목")
    text = page(app)
    select = text[text.index("<select"):text.index("</select>")]
    assert "가짜&lt;b&gt;과목" in select and "<b>" not in select
    assert "직접가짜과목" in select and "지난가짜과목" not in select


@pytest.mark.parametrize("form, title", [({}, "그냥 공부"), ({"title": " "}, "그냥 공부"),
                                         ({"title": "가짜 복습"}, "가짜 복습")])
def test_quick_start(app, store, clock, opener, form, title):
    """39-A"""
    assert ">그냥 공부 시작</button>" in page(app)
    assert post(app, "/quick", **form) == 303
    (item,) = listed(store, clock)
    assert (item.title, item.kind, item.due) == (title, "temp", None)
    assert started(store) == item.key
    assert opener.opened == [] and store.launches() == []


@pytest.mark.parametrize("before, form, after", [
    (False, {}, False), (False, {"study": "1"}, True), (True, {}, True),
])
def test_quick_study_mode(app, store, before, form, after):
    """39-B"""
    from deskmate import control

    control.set_hand_study(store, before)
    post(app, "/quick", **form)
    assert control.is_hand_study(store) is after


@pytest.mark.parametrize("token", ["", "x"])
def test_quick_refused(app, store, token):
    """39-C"""
    from deskmate import control

    assert post(app, "/quick", token=token, study="1") == 403
    assert store.tasks() == [] and started(store) is None
    assert not control.is_hand_study(store)


def _studied(app, desk, cfg, store, probe, clock):
    post(app, "/quick", title="가짜 복습 모음")
    key = started(store)
    show(probe, desk.report)
    run_ticks(desk.recorder(cfg, store, probe, clock), clock, 3)
    return key


def test_quick_classifies_without_linking(app, desk, cfg, store, probe, clock, data_dir):
    """39-D"""
    key = _studied(app, desk, cfg, store, probe, clock)
    assert query(data_dir, "SELECT DISTINCT category, todo_key FROM activity") == [("task", key)]
    assert store.task_files() == {}


def test_temp_ends_next_day(app, desk, cfg, store, probe, clock, data_dir):
    """39-E"""
    key = _studied(app, desk, cfg, store, probe, clock)
    clock.advance(3600)
    recorder = desk.recorder(cfg, store, probe, clock)
    show(probe, desk.blank)
    run_ticks(recorder, clock, 1)
    assert started(store) is None
    assert [t.key for t in listed(store, clock)] == [key]  # 오늘은 남는다

    clock.advance(86400)
    assert listed(store, clock) == []
    assert "가짜 복습 모음" not in page(app)
    show(probe, desk.window("winword.exe", "가짜 복습 모음 - Word"))
    run_ticks(recorder, clock, 1)
    last = query(data_dir, "SELECT todo_key FROM activity ORDER BY ts DESC LIMIT 1")
    assert last == [(None,)]


def test_running_temp_stays_listed(app, store, clock):
    """39-E: 진행 중이면 기록이 없어도 남는다."""
    post(app, "/quick")
    assert [t.key for t in listed(store, clock)] == [started(store)]
