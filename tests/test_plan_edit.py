"""오늘 계획 고치기 (PLAN.md ⑥-3). 가짜 데이터만.

약속: POST /plan (action=edit|accept|close), POST /plan/edit (op=up|down|remove|length|start|add,
index, value | key). store.day_plan(day)["state"] 는 shown|editing|accepted|closed.
표 plan_versions(day, seq, ts, source, items): source 는 auto|user.
"""
import json
from datetime import timedelta

import pytest

from conftest import T0
from stage3 import Opener
from stage5 import config, rows
from test_day_plan import WORK, todo
from test_edit import page, post


@pytest.fixture
def plan_app(store, data_dir, clock):
    from deskmate import web

    app = web.App(store, config(data_dir, **WORK), clock, Opener(), lambda: ())
    todo(store, "가짜 기말", 1)
    todo(store, "가짜 숙제", 4)
    page(app)
    return app


def texts(store):
    return [i["text"] for i in store.day_plan(str(T0.date()))["items"]]


def edit(app, **form):
    return post(app, "/plan/edit", **form)


def test_edit_controls(plan_app, store):
    assert ">고치기</button>" in page(plan_app)
    assert post(plan_app, "/plan", action="edit") == 303
    assert store.day_plan(str(T0.date()))["state"] == "editing"
    text = page(plan_app)
    for part in ('action="/plan/edit"', ">↑</button>", ">↓</button>", ">✕</button>",
                 "+ 넣기", 'name="value"', ">이대로 하기</button>"):
        assert part in text


def test_reorder(plan_app, store):
    post(plan_app, "/plan", action="edit")
    assert edit(plan_app, op="down", index="0") == 303
    assert texts(store) == ["14:00 가짜 숙제 1시간", "16:00 가짜 기말 1시간"]
    assert edit(plan_app, op="up", index="1") == 303
    assert texts(store) == ["14:00 가짜 기말 1시간", "16:00 가짜 숙제 1시간"]


def test_length(plan_app, store):
    post(plan_app, "/plan", action="edit")
    assert edit(plan_app, op="length", index="0", value="30") == 303
    assert texts(store) == ["14:00 가짜 기말 30분", "16:00 가짜 숙제 1시간"]
    assert edit(plan_app, op="length", index="0", value="120") == 303
    assert texts(store) == ["16:00 가짜 기말 2시간", "자리 없음 가짜 숙제 1시간"]
    assert edit(plan_app, op="length", index="0", value="45") == 400
    assert texts(store)[0] == "16:00 가짜 기말 2시간"


def test_remove_and_add(plan_app, store):
    other = todo(store, "가짜 읽기", 30)
    post(plan_app, "/plan", action="edit")
    assert edit(plan_app, op="remove", index="0") == 303
    assert texts(store) == ["14:00 가짜 숙제 1시간"]
    assert edit(plan_app, op="add", key=other) == 303
    assert edit(plan_app, op="length", index="1", value="30") == 303
    assert texts(store) == ["14:00 가짜 숙제 1시간", "16:00 가짜 읽기 30분"]  # 15시는 수업
    assert edit(plan_app, op="add", key=other) == 409      # 이미 있음
    assert edit(plan_app, op="add", key="my:99999") == 404


def test_pin_start(plan_app, store):
    post(plan_app, "/plan", action="edit")
    assert edit(plan_app, op="start", index="1", value="17:00") == 303
    assert texts(store) == ["14:00 가짜 기말 1시간", "17:00 가짜 숙제 1시간"]
    assert edit(plan_app, op="start", index="1", value="25:99") == 400
    assert edit(plan_app, op="down", index="0") == 303  # 순서를 바꾸면 고정이 풀린다
    assert texts(store) == ["14:00 가짜 숙제 1시간", "16:00 가짜 기말 1시간"]


def test_only_while_editing(plan_app, store):
    assert edit(plan_app, op="down", index="0") == 409
    assert texts(store) == ["14:00 가짜 기말 1시간", "16:00 가짜 숙제 1시간"]
    assert edit(plan_app, op="nope", index="0") in (400, 409)


def test_confirm_alerts_and_records(plan_app, store, data_dir, clock):
    from deskmate import coach

    post(plan_app, "/plan", action="edit")
    edit(plan_app, op="down", index="0")
    assert post(plan_app, "/plan", action="accept") == 303
    assert store.day_plan(str(T0.date()))["state"] == "accepted"
    versions = [(s, [i["text"] for i in json.loads(items)])
                for s, items in rows(data_dir, "plan_versions", "source, items")]
    assert versions == [("auto", ["14:00 가짜 기말 1시간", "16:00 가짜 숙제 1시간"]),
                        ("user", ["14:00 가짜 숙제 1시간", "16:00 가짜 기말 1시간"])]
    assert any(r[0] == "계획 고침 확정: 처음 2개 → 고친 뒤 2개"
               for r in rows(data_dir, "decisions", "reason"))
    sent = []
    watcher = coach.Coach(store, plan_app.cfg, clock, sent.append, Opener())
    clock.advance(4 * 3600)
    watcher.tick()
    assert sent == ["가짜 숙제 할 시간이에요"]


def test_edit_again_after_accept(plan_app, store, data_dir):
    post(plan_app, "/plan", action="accept")
    assert ">고치기</button>" in page(plan_app)
    assert post(plan_app, "/plan", action="edit") == 303
    assert store.day_plan(str(T0.date()))["state"] == "editing"
    edit(plan_app, op="remove", index="1")
    post(plan_app, "/plan", action="accept")
    assert [s for s, in rows(data_dir, "plan_versions", "source")] == ["auto", "user"]
    assert texts(store) == ["14:00 가짜 기말 1시간"]
