"""작업 환경 창 빼기 (PLAN.md "화면 다시 만들기" ②). 가짜 파일, 프로그램, 주소만 쓴다.

약속:
- POST /env/remove, /env/restore : token, key, kind, item
- env_removed 테이블: todo_key, kind, item, how("user"|"auto"), removed_ts, restored_ts
- 뺀 것은 launcher.targets 에서 걸러진다. 알아서 빼기는 파일과 프로그램만, "시작" 때와
  화면을 그릴 때 판단한다.
"""
import re
from datetime import timedelta
from urllib.parse import urlencode

import pytest

from conftest import T0
from lms_fakes import query
from stage3 import Opener, add_todo

REPORT, PLAYER = ("file", "report.docx"), ("program", "player.exe")
WEB = ("web", "https://docs.example.org/a")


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


def post(app, route, **form):
    return request(app, "POST", route, **{"token": app.token, **form})[0]


def page(app):
    return request(app)[2].decode("utf-8")


@pytest.fixture
def todo(store, monkeypatch):
    """열 것이 파일, 프로그램, 웹, LMS 페이지 하나씩인 할 일."""
    from deskmate import environment

    env = environment.Environment(
        (("report.docx", r"C:\Fake\report.docx"),), (("player.exe", r"C:\Fake\player.exe"),),
        "https://canvas.example.com/a/1", (("https://docs.example.org/a", "whale.exe"),))
    monkeypatch.setattr(environment, "build", lambda *a, **k: env)
    return add_todo(store)


@pytest.fixture
def cfg(data_dir):
    from conftest import make_config

    return make_config(data_dir, lms_url="https://canvas.example.com")


def targets(store, cfg, key):
    from deskmate import environment, launcher

    return {item for item, _ in launcher.targets(
        store, cfg, environment.build(store, key), key)}


def removed(data_dir):
    return query(data_dir, "SELECT kind, item, how, restored_ts IS NOT NULL FROM env_removed")


@pytest.mark.parametrize("item", [REPORT, PLAYER, WEB,
                                  ("url", "https://canvas.example.com/a/1")])
def test_remove_and_restore(app, store, cfg, data_dir, opener, todo, item):
    """X-1"""
    assert page(app).count('action="/env/remove"') == 4
    form = {"key": todo, "kind": item[0], "item": item[1]}
    assert post(app, "/env/remove", **form) == 303
    assert item not in targets(store, cfg, todo) and len(targets(store, cfg, todo)) == 3
    text = page(app)
    assert "뺐어요 ↺" in text and text.count('action="/env/remove"') == 3
    assert removed(data_dir) == [(*item, "user", 0)]
    post(app, "/start", key=todo)
    assert len(opener.opened) == 3

    assert post(app, "/env/restore", **form) == 303
    assert item in targets(store, cfg, todo)
    assert removed(data_dir) == [(*item, "user", 1)]


def test_undo_chip_disappears(app, clock, todo):
    """X-1: 직접 뺀 것의 ↺는 잠깐만."""
    post(app, "/env/remove", key=todo, kind=REPORT[0], item=REPORT[1])
    clock.advance(11)
    assert "뺐어요" not in page(app)


def test_removal_is_per_todo(app, store, cfg, todo):
    """X-1"""
    other = add_todo(store, "다른 가짜 일")
    post(app, "/env/remove", key=todo, kind=REPORT[0], item=REPORT[1])
    assert REPORT in targets(store, cfg, other)


@pytest.mark.parametrize("change, status", [({"token": "x"}, 403), ({"key": "my:999"}, 404),
                                            ({"item": "없는.docx"}, 404)])
def test_remove_refused(app, data_dir, todo, change, status):
    """X-1"""
    form = {"key": todo, "kind": "file", "item": "report.docx", **change}
    assert post(app, "/env/remove", **form) == status
    assert removed(data_dir) == []


def started(store, key, when, item, closed=True, source="start", result="ok", paused=False):
    """when 에 DeskMate 가 item 을 열었고, closed 면 30초 뒤에 닫혔다."""
    from deskmate.models import Window

    store.add_launch(when, source, key, [("ours", item, result)])
    kind, value = item
    app_name = value if kind == "program" else "winword.exe"
    window = (Window(app_name, "", "가짜 창"), value if kind == "file" else None)
    last = when + timedelta(seconds=30 if closed else 180)
    moment = when + timedelta(seconds=5)
    while moment <= last:
        store.track_windows([window], moment, 60)
        moment += timedelta(seconds=25)
    store.track_windows([], moment, 60)
    if paused:
        store.add_event(when + timedelta(seconds=40), "pause")


def history(store, key, item, pattern, **values):
    """pattern: 오래된 것부터, True 면 바로 닫음."""
    for n, closed in enumerate(pattern):
        started(store, key, T0 - timedelta(hours=len(pattern) - n), item, closed, **values)


@pytest.mark.parametrize("item", [REPORT, PLAYER])
@pytest.mark.parametrize("pattern", [(True, True), (True, False, True), (False, True, True)])
def test_auto_removes(app, store, cfg, data_dir, todo, item, pattern):
    """X-2"""
    history(store, todo, item, pattern)
    text = page(app)
    assert "자동으로 뺐어요 ↺" in text
    assert item not in targets(store, cfg, todo)
    page(app)
    assert removed(data_dir) == [(*item, "auto", 0)]


@pytest.mark.parametrize("item, pattern, values", [
    (REPORT, (True,), {}),
    (REPORT, (True, True, False, False), {}),  # 최근 3번 중 1번
    (WEB, (True, True, True), {}),
    (("url", "https://canvas.example.com/a/1"), (True, True), {}),
    (REPORT, (True, True), {"source": "resume"}),
    (REPORT, (True, True), {"source": "auto"}),
    (REPORT, (True, True), {"result": "failed"}),
    (REPORT, (True, True), {"paused": True}),
])
def test_auto_keeps(app, store, data_dir, todo, item, pattern, values):
    """X-2"""
    history(store, todo, item, pattern, **values)
    page(app)
    assert removed(data_dir) == []


def test_auto_decides_before_opening(app, store, opener, todo):
    """X-2: 화면을 열지 않았어도 다음 "시작"부터 안 연다."""
    history(store, todo, REPORT, (True, True))
    post(app, "/start", key=todo)
    assert r"C:\Fake\report.docx" not in opener.opened and len(opener.opened) == 3


def test_faded_until_next_start_and_recount(app, store, cfg, clock, data_dir, todo):
    """X-3"""
    history(store, todo, REPORT, (True, True))
    assert "자동으로 뺐어요" in page(app)
    clock.advance(3600)
    assert "자동으로 뺐어요" in page(app)
    post(app, "/start", key=todo)
    assert "자동으로 뺐어요" not in page(app)

    assert post(app, "/env/restore", key=todo, kind=REPORT[0], item=REPORT[1]) == 303
    page(app)
    assert REPORT in targets(store, cfg, todo)  # 되돌리기 전의 기록은 다시 세지 않는다
    assert removed(data_dir) == [(*REPORT, "auto", 1)]
    for hours in (1, 2):
        started(store, todo, clock.now() + timedelta(hours=hours), REPORT)
    clock.advance(3 * 3600)
    page(app)
    assert REPORT not in targets(store, cfg, todo)
    assert len(removed(data_dir)) == 2


def test_wipe_clears_removals(app, store, data_dir, todo):
    post(app, "/env/remove", key=todo, kind=REPORT[0], item=REPORT[1])
    store.wipe_all()
    assert removed(data_dir) == []


def test_excluded_item_not_shown(store, data_dir, clock, todo):
    from conftest import make_config
    from deskmate import web

    cfg = make_config(data_dir, exclude_words=("report",))
    app = web.App(store, cfg, clock, Opener(), lambda: ())
    store.add_env_removed(todo, *REPORT, "auto", clock.now())
    assert "report.docx" not in page(app)


@pytest.mark.parametrize("action, count", [("open", 0), ("ask", 1)])
def test_notification_opens(app, store, data_dir, todo, action, count):
    """X-2: 알림 버튼으로 연 것은 세고, 저절로 연 것은 세지 않는다."""
    from stage5 import seed_suggestion

    history(store, todo, REPORT, (True, True), source="suggestion")
    for number, launch in enumerate(store.launches(), 1):
        seed_suggestion(data_dir, number, T0, target=todo, action=action, reaction="accept")
        store.set_suggestion_launch(number, launch["id"])
    page(app)
    assert len(removed(data_dir)) == count
