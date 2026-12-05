"""쓴 프로그램도 작업 환경에 (PLAN.md, 요구사항 20). 가짜 프로그램만."""
from datetime import timedelta

import pytest

from conftest import T0
from stage3 import Opener, add_todo, win
from stage5 import seed_activity
from test_edit import page, request


def programs(store, key):
    from deskmate import environment

    return [app for app, _ in environment.build(store, key).programs]


def use(store, key, app, minutes, end=T0, **more):
    seed_activity(store, end, minutes, "task", key, app=app, title="가짜 창", **more)
    return end - timedelta(minutes=minutes)


@pytest.mark.parametrize("tool, rest, included", [
    (2, 18, True),    # 2분, 10%
    (1.5, 5, False),  # 2분 미만
    (3, 30, False),   # 10% 미만
])
def test_both_thresholds(store, tool, rest, included):
    key = add_todo(store)
    start = use(store, key, "faketool.exe", tool)
    use(store, key, "", rest, end=start)
    assert ("faketool.exe" in programs(store, key)) is included


def test_not_counted(store):
    key = add_todo(store)
    end = T0
    for app, more in (("fakedoc.exe", {"file": "fake.txt"}), ("explorer.exe", {}),
                      ("pythonw.exe", {}), ("faketool.exe", {})):
        end = use(store, key, app, 3, end=end, **more)
    assert programs(store, key) == ["faketool.exe"]


def test_guessed_not_counted(store, data_dir):
    from stage5 import query

    key = add_todo(store)
    use(store, key, "faketool.exe", 3)
    for row in store.activity_between(T0 - timedelta(hours=1), T0):
        store._db.execute("INSERT INTO judgments VALUES (?, NULL, NULL, 8, 'llm', 0)",
                          (row.ts.isoformat(timespec="seconds"),))
    store._db.commit()
    assert programs(store, key) == []


def test_last_three_sessions(store):
    key = add_todo(store)
    for hours, app in ((0, "new1.exe"), (2, "new2.exe"), (4, "new3.exe"), (6, "old.exe")):
        use(store, key, app, 3, end=T0 - timedelta(hours=hours))
    assert sorted(programs(store, key)) == ["new1.exe", "new2.exe", "new3.exe"]


@pytest.fixture
def used(store, tmp_path):
    exe = tmp_path / "faketool.exe"
    exe.write_text("")
    window = win("faketool.exe", "가짜 창", str(exe))
    key = add_todo(store)
    use(store, key, "faketool.exe", 3)
    store.track_windows([(window, None)], T0 - timedelta(minutes=1), 15)
    return key, window


@pytest.mark.parametrize("is_open", [True, False])
def test_open_is_shown_not_reopened(cfg, store, clock, used, is_open):
    from deskmate import web

    key, window = used
    opener = Opener()
    app = web.App(store, cfg, clock, opener, lambda: (window,) if is_open else ())
    assert ("faketool · 열려 있음" in page(app)) is is_open
    assert request(app, "POST", "/start", token=app.token, key=key)[0] == 303
    assert bool(opener.programs) is not is_open
    assert ("열려 있음: faketool" in page(app)) is is_open
    rows = [r for r in store.launches() if r["todo_key"] == key]
    assert not any(i["result"] == "companion" or i["set"] == "already_open"
                   and i["result"] == "companion" for i in store.launch_items(rows[-1]["id"]))
