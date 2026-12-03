"""42 — 정답 붙이기. 가짜 창 제목과 단어만 쓴다.

약속:
- labels.make_sample(store, cfg, now, seed=0) -> 만든 개수 (200개를 못 채우면 0, 있으면 안 바꿈)
- labels.items(store) -> [{"ts", "stratum", "weight", "category", "todo_key"}] (뽑은 순서)
  category 는 아직이면 None, 건너뛰었으면 "skip"
- labels.answer(store, cfg, ts, choice, now) -> bool. choice "study"|"rest"|"away"|"skip"|할 일 key
- web: GET /label, POST /label/sample (token), POST /label (token, ts, choice)
"""
from collections import Counter
from datetime import timedelta
from urllib.parse import urlencode

import pytest

from lms_fakes import copy_project, query, run_cli
from stage3 import Opener, add_todo
from stage5 import at, config


def seed(store, day, hour, category, count, title=None, app="fakeapp.exe", step=20,
         todo_key=None, presence="active", judged=True):
    """10분마다 다른 제목이 되게 step 분 간격으로."""
    from deskmate.models import Activity, Record

    shift = timedelta(seconds={"rest": 30, "away": 60}.get(category, 0))  # 시각이 겹치지 않게
    times = [at(hour, 0, -day) + shift + timedelta(minutes=step * i / 10) for i in range(count)]
    store.insert_records([
        Record(t, app, title or f"가짜 창 {day}-{hour}-{category}-{i}", presence, "input")
        for i, t in enumerate(times)])
    store.add_activities([Activity(t, category, todo_key, 8) for t in times])
    if judged:
        store.add_judgments([(t, category, todo_key, 8, False) for t in times])
    return times


def fill(store):
    """칸마다 크기가 다르다: 한 칸이 아주 크다."""
    for day in (1, 2, 3):
        for hour in (1, 7, 13, 19):
            for category in ("study", "rest", "away"):
                seed(store, day, hour, category, 12)
    seed(store, 4, 19, "rest", 600, step=5)


@pytest.fixture
def cfg(data_dir):
    return config(data_dir, exclude_words=("비밀일기",))


def make(store, cfg, clock):
    from deskmate import labels

    return labels.make_sample(store, cfg, clock.now())


def test_sample_200_evenly(store, cfg, clock):
    from deskmate import labels

    fill(store)
    assert make(store, cfg, clock) == 200
    items = labels.items(store)
    assert len({i["ts"] for i in items}) == 200
    counts = Counter(i["stratum"] for i in items)
    assert len(counts) == 12  # 시간대 4 × 있는 분류 3
    assert max(counts.values()) - min(counts.values()) <= 1
    days = Counter(i["ts"][:10] for i in items)
    assert len(days) == 4
    assert all(i["weight"] > 0 and i["category"] is None for i in items)


def test_sample_kept(store, cfg, clock):
    from deskmate import labels

    fill(store)
    make(store, cfg, clock)
    first = labels.items(store)
    seed(store, 5, 10, "study", 50)
    make(store, cfg, clock)
    assert labels.items(store) == first


def test_not_enough(store, cfg, clock):
    from deskmate import labels

    seed(store, 1, 10, "study", 50)
    assert make(store, cfg, clock) == 0 and labels.items(store) == []


def test_left_out(store, cfg, clock):
    from deskmate import labels

    fill(store)
    excluded = seed(store, 5, 10, None, 20, presence="excluded")
    secret = seed(store, 6, 10, "study", 20, title="비밀일기 보기")
    old = seed(store, 7, 10, "study", 20, judged=False)
    make(store, cfg, clock)
    picked = {i["ts"] for i in labels.items(store)}
    assert not picked & {t.isoformat() for t in excluded + secret + old}


def test_same_title_not_twice_within_10_minutes(store, cfg, clock):
    from deskmate import labels

    fill(store)
    seed(store, 5, 10, "task", 300, title="가짜 같은 창", step=5, todo_key="my:1")
    make(store, cfg, clock)
    same = sorted(i["ts"] for i in labels.items(store) if i["ts"].startswith("2026-11-27T"))
    from datetime import datetime

    gaps = [datetime.fromisoformat(b) - datetime.fromisoformat(a)
            for a, b in zip(same, same[1:])]
    assert same and all(g >= timedelta(minutes=10) for g in gaps)


def test_answer_and_skip(store, cfg, clock):
    from deskmate import labels

    key = add_todo(store)
    fill(store)
    make(store, cfg, clock)
    first, second = labels.items(store)[:2]
    assert labels.answer(store, cfg, first["ts"], key, clock.now())
    assert labels.answer(store, cfg, first["ts"], "study", clock.now())  # 고치기
    assert labels.answer(store, cfg, second["ts"], "skip", clock.now())
    for bad in ("party", "my:999", ""):
        assert not labels.answer(store, cfg, first["ts"], bad, clock.now())
    assert not labels.answer(store, cfg, "2000-01-01T00:00:00+09:00", "study", clock.now())

    items = {i["ts"]: i for i in labels.items(store)}
    assert items[first["ts"]]["category"] == "study"
    assert items[second["ts"]]["category"] == "skip"
    replaced = [i for i in labels.items(store) if i["stratum"] == second["stratum"]
                and i["category"] != "skip"]
    assert len(items) == 201 and replaced
    # 분류에는 되먹이지 않는다.
    assert query(cfg.data_dir, "SELECT COUNT(*) FROM title_answers") == [(0,)]


@pytest.fixture
def app(cfg, store, clock):
    from deskmate import web

    return web.App(store, cfg, clock, Opener(), lambda: ())


def request(app, method="GET", route="/label", host=None, **form):
    headers = {"Host": host or f"127.0.0.1:{app.cfg.web_port}"}
    return app.handle(method, route, headers, urlencode(form).encode())


def test_page(app, store, cfg, clock):
    from deskmate import labels

    for day in (1, 2, 3):
        for hour in (1, 7, 13, 19):
            for category in ("study", "rest", "away"):
                seed(store, day, hour, category, 12, app="<b>x</b>.exe")
    assert request(app, "POST", "/label/sample", token=app.token)[0] in (200, 303)
    status, _, body = request(app)
    text = body.decode()
    assert status == 200
    assert "&lt;b&gt;" in text and "<b>x" not in text
    # 시스템의 분류는 보이지 않는다 (선택지의 value 와 한글 이름만).
    item = labels.items(store)[0]
    assert item["stratum"] not in text
    for label in ("공부", "휴식", "자리 비움", "모르겠음"):
        assert label in text
    assert "checked" not in text and "selected" not in text

    status = request(app, "POST", "/label", token=app.token, ts=item["ts"], choice="rest")[0]
    assert status in (200, 303)
    assert labels.items(store)[0]["category"] == "rest"


def test_refused(app, store, cfg, clock):
    from deskmate import labels

    fill(store)
    assert request(app, "POST", "/label/sample", token="x")[0] == 403
    assert labels.items(store) == []
    assert request(app, host="evil.example.com")[0] == 403
    make(store, cfg, clock)
    ts = labels.items(store)[0]["ts"]
    assert request(app, "POST", "/label", token="x", ts=ts, choice="rest")[0] == 403
    assert request(app, "POST", "/label", token=app.token, ts=ts, choice="party")[0] >= 400
    assert labels.items(store)[0]["category"] is None


def test_wipe(tmp_path):
    from deskmate.store import Store

    project = copy_project(tmp_path)
    Store.open(project / "data").close()
    for table in ("labels", "eval_answers"):
        columns = query(project / "data", f"PRAGMA table_info({table})")
        assert columns, table
        query(project / "data", f"INSERT INTO {table} VALUES ({','.join('?' * len(columns))})",
              (1,) * len(columns))
    assert run_cli(project, "wipe", "--yes").returncode == 0
    for table in ("labels", "eval_answers"):
        assert query(project / "data", f"SELECT COUNT(*) FROM {table}") == [(0,)]
