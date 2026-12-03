"""할 일 목록 세 칸 (PLAN.md 6). 가짜 데이터만. T0 는 2026-12-02(수).

약속: <li class="group" data-group="today|week|long"> 제목에 "(개수)", 뒤따르는 줄이 그 칸.
POST /fold (group), POST /routine/start (id)
"""
import re
from urllib.parse import urlencode

import pytest

from stage3 import Opener, add_todo
from stage5 import seed_routine


@pytest.fixture
def app(cfg, store, clock):
    from deskmate import web

    return web.App(store, cfg, clock, Opener(), lambda: ())


def request(app, method="GET", route="/", **form):
    headers = {"Host": f"127.0.0.1:{app.cfg.web_port}"}
    return app.handle(method, route, headers, urlencode(form).encode())


def post(app, route, **form):
    return request(app, "POST", route, **{"token": app.token, **form})[0]


def groups(app):
    """{칸: (제목 글자, [줄 제목])}"""
    text = request(app)[2].decode("utf-8")
    parts = re.split(r'<li class="group" data-group="(\w+)">', text)
    return {name: (re.sub(r"<[^>]+>", "", body.split("</li>")[0]),
                   re.findall(r'<span class="title">(.*?)</span>', body))
            for name, body in zip(parts[1::2], parts[2::2])}


def add(store, title, due=None):
    from deskmate import todos

    return todos.add(store, title, due=due)


def seed(store):
    add(store, "가짜 지난 일", "2026-12-01T23:59")
    add(store, "가짜 오늘", "2026-12-02T23:59")
    add(store, "가짜 내일", "2026-12-03T23:59")
    add(store, "가짜 모레", "2026-12-04T23:59")
    add(store, "가짜 이레", "2026-12-09T23:59")
    add(store, "가짜 여드레", "2026-12-10T23:59")
    add(store, "가짜 마감 없음")


def test_split(app, store):
    """G-1"""
    seed(store)
    found = groups(app)
    assert list(found) == ["today", "week", "long"]
    assert found["today"][1] == ["가짜 지난 일", "가짜 오늘", "가짜 내일"]
    assert found["week"][1] == ["가짜 모레", "가짜 이레"]
    assert found["long"][1] == ["가짜 여드레", "가짜 마감 없음"]
    for name, title, count in (("today", "오늘", 3), ("week", "이번 주", 2),
                               ("long", "길게 하는 일", 2)):
        assert f"{title} ({count})" in found[name][0]


def test_today_wins(app, store, data_dir, clock):
    """G-1: 반복 일, 이어할 일, 체크한 일은 오늘 칸에만."""
    routine_key = add(store, "가짜 반복 과제", "2026-12-08T23:59")
    resumed = add(store, "가짜 이어할 일")
    checked = add(store, "가짜 체크", "2026-12-20T23:59")
    add(store, "가짜 오늘", "2026-12-02T23:59")
    seed_routine(data_dir, 1, kind="todo", value=routine_key, answer=1)
    store.add_resume_offer(clock.now(), resumed, clock.now())
    post(app, "/done", key=checked)
    found = groups(app)
    assert found["today"][1] == ["가짜 이어할 일", "가짜 오늘", "가짜 반복 과제", "가짜 체크"]
    assert found["week"][1] == [] and found["long"][1] == []


def test_fold_is_kept(app, store, cfg, clock):
    """G-2"""
    from deskmate import web

    seed(store)
    assert post(app, "/fold", group="week", token="x") == 403
    assert post(app, "/fold", group="today") == 400
    assert post(app, "/fold", group="week") == 303
    again = web.App(store, cfg, clock, Opener(), lambda: ())
    found = groups(again)
    assert found["week"][1] == [] and "이번 주 (2)" in found["week"][0]
    assert found["long"][1]
    post(again, "/fold", group="week")
    assert groups(again)["week"][1]


def test_routine_row(app, store, data_dir, monkeypatch):
    """G-3"""
    from deskmate import launcher

    opened = []
    monkeypatch.setattr(launcher, "open_one",
                        lambda store, cfg, kind, value, *a: opened.append((kind, value)) or True)
    seed_routine(data_dir, 1, kind="program", value="fakeapp.exe", answer=1)
    seed_routine(data_dir, 2, kind="site", value="가짜사이트", answer=1, unit="weekly",
                 weekday=2)
    title, rows = groups(app)["today"]
    assert rows == ["fakeapp.exe", "가짜사이트"] and "(2)" in title
    assert request(app)[2].decode().count('action="/routine/start"') == 2

    assert post(app, "/routine/start", id=1, token="x") == 403
    assert post(app, "/routine/start", id=99) == 404 and opened == []
    assert post(app, "/routine/start", id=2) == 303
    assert opened == [("site", "가짜사이트")]


@pytest.mark.parametrize("values", [
    {"answer": None}, {"answer": 0}, {"answer": 1, "active": 0},
    {"answer": 1, "unit": "weekly", "weekday": 3}])
def test_routine_not_today(app, data_dir, values):
    """G-3"""
    seed_routine(data_dir, 1, **values)
    assert groups(app)["today"][1] == []
    assert post(app, "/routine/start", id=1) == 404
