"""할 일 편집 (PLAN.md 가). 가짜 데이터만.

약속: POST /rename (key, title), POST /delete (key; confirm=1 이 있어야 지움).
편집 칸은 줄 안의 <details class="edit"> (열린 채 돌아오면 open).
"""
import re
from datetime import timedelta
from urllib.parse import urlencode

import pytest

from conftest import T0
from lms_fakes import seed_assignment, seed_course
from stage3 import Opener, add_todo, start, started
from stage5 import seed_activity, seed_routine


@pytest.fixture
def app(cfg, store, clock):
    from deskmate import web

    return web.App(store, cfg, clock, Opener(), lambda: ())


@pytest.fixture
def lms(data_dir):
    seed_course(data_dir)
    seed_assignment(data_dir, 11, name="가짜 원래 과제")
    return "lms:11"


def request(app, method="GET", route="/", **form):
    headers = {"Host": f"127.0.0.1:{app.cfg.web_port}"}
    return app.handle(method, route, headers, urlencode(form).encode())


def post(app, route, **form):
    return request(app, "POST", route, **{"token": app.token, **form})[0]


def page(app):
    return request(app)[2].decode("utf-8")


def row(app, title):
    return next(r for r in re.findall(r'<li class="todo.*?</li>', page(app), re.S) if title in r)


def listed(store):
    from deskmate import todos

    return {t.key: t.title for t in todos.list_todos(store, include_done=True, now=T0)}


def test_panel(app, store):
    key = add_todo(store, "가짜 <b>일")
    text = row(app, "&lt;b&gt;")
    summary = re.search(r"<summary.*?</summary>", text, re.S)[0]
    assert '<details class="edit">' in text and '<span class="title">' in summary
    assert "<form" not in summary and "<b>일" not in text
    panel = text.split("</summary>", 1)[1]
    for part in ('action="/rename"', 'action="/goal"', "시작하면 열리는 창", "아직 배운 창 없음",
                 'action="/delete"', ">삭제</button>", ">닫기</a>"):
        assert part in panel, part
    assert ":hover .chips" not in page(app) and ":hover .goaledit" not in page(app)
    assert key


@pytest.mark.parametrize("source", ["my", "lms"])
def test_rename(app, store, data_dir, lms, source):
    key = add_todo(store, "가짜 원래 과제") if source == "my" else lms
    assert post(app, "/rename", key=key, title=" 가짜 새 이름 ") == 303
    assert listed(store)[key] == "가짜 새 이름"
    seed_assignment_again = source == "lms"
    if seed_assignment_again:  # 동기화는 과제 행을 다시 쓴다
        from lms_fakes import query

        query(data_dir, "UPDATE assignments SET name = '가짜 원래 과제' WHERE id = 11")
        assert listed(store)[key] == "가짜 새 이름"
    assert '<details class="edit" open>' in row(app, "가짜 새 이름")
    assert '<details class="edit" open>' not in page(app)  # 한 번만


def test_renamed_lms_still_classified(store, app, cfg, lms):
    from deskmate import todos
    from deskmate.classify import classify

    post(app, "/rename", key=lms, title="가짜 별명")
    items = todos.list_todos(store, now=T0)
    for title in ("가짜 원래 과제 - Word", "가짜 별명 - Word"):
        assert classify("winword.exe", title, "active", items, cfg).todo_key == lms


@pytest.mark.parametrize("change, status", [
    ({"title": "  "}, 400), ({"token": "x"}, 403), ({"key": "my:999"}, 404)])
def test_rename_refused(app, store, change, status):
    key = add_todo(store, "가짜 일")
    assert post(app, "/rename", **{"key": key, "title": "새 이름", **change}) == status
    assert listed(store)[key] == "가짜 일"


@pytest.mark.parametrize("source", ["my", "lms"])
def test_delete(app, store, data_dir, clock, lms, source):
    key = add_todo(store, "가짜 지울 일") if source == "my" else lms
    name = listed(store)[key]
    seed_activity(store, clock.now() - timedelta(hours=1), 10, "task", key)
    store.set_goal(key, 60)
    start(store, key, clock)

    status, _, body = request(app, "POST", "/delete", token=app.token, key=key)
    assert status == 200 and 'name="confirm"' in body.decode() and name in body.decode()
    assert key in listed(store)

    assert post(app, "/delete", key=key, confirm="1") == 303
    assert key not in listed(store) and started(store) is None
    assert name not in page(app) and key not in store.goals()
    assert len(store.task_ticks(key, clock.now())) == 120  # 지난 기록은 남는다
    if source == "lms":
        from lms_fakes import query

        assert query(data_dir, "SELECT COUNT(*) FROM assignments")[0][0] == 1
        store.wipe_all()
        assert key not in listed(store)
    else:
        assert store.tasks() == []


@pytest.mark.parametrize("change, status", [({"token": "x"}, 403), ({"key": "my:999"}, 404)])
def test_delete_refused(app, store, change, status):
    key = add_todo(store)
    assert post(app, "/delete", **{"key": key, "confirm": "1", **change}) == status
    assert request(app, "GET", "/delete")[0] >= 400
    assert key in listed(store)


def test_deleted_routine_hidden(app, store, data_dir):
    key = add_todo(store, "가짜 반복 과제")
    seed_routine(data_dir, 1, kind="todo", value=key)
    post(app, "/delete", key=key, confirm="1")
    assert key not in page(app)
