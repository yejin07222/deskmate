"""42 — 정답 붙이기. 가짜 창 제목과 단어만 쓴다.

약속:
- labels.make_sample(store, cfg, now, seed=0) -> 만든 개수 (200개를 못 채우면 0, 있으면 안 바꿈)
- labels.items(store) -> [{"ts", "stratum", "weight", "category", "todo_key"}] (뽑은 순서)
  category 는 아직이면 None, 건너뛰었으면 "skip"
- labels.answer(store, cfg, ts, choice, now) -> bool. choice "study"|"rest"|"away"|"skip"|할 일 key
- web: GET /label, POST /label/sample (token), POST /label (token, ts, choice)
- (다시 뽑기) labels.period(store) -> (since, until) | None. 표본을 만든 날 포함 3일, 전전날 0시부터.
  GET /label?back=N: N번째로 최근에 답한 틱. 키 폼은 data-key="1".."9","0".
  evaluate.report(...)["sample"] 로 기간과 칸별 개수와 모름 개수를 보고서에 적는다.
"""
from collections import Counter
from datetime import datetime, timedelta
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
    assert set(days) == {"2026-11-30", "2026-12-01"}  # 최근 3일(11/30 0시 ~ 12/02 10시) 안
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
    seeded = seed(store, 1, 10, "task", 300, title="가짜 같은 창", step=5, todo_key="my:1")
    make(store, cfg, clock)
    seeded = {t.isoformat() for t in seeded}
    same = sorted(i["ts"] for i in labels.items(store) if i["ts"] in seeded)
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


# ---- 최근 3일에서 다시 뽑기, 빠른 입력 (PLAN.md "정답 붙이기 다시 뽑기") ----

SINCE = "2026-11-30T00:00:00+09:00"  # T0(12/02 10:00) 의 전전날 0시
UNTIL = "2026-12-02T10:00:00+09:00"


def seed_own(store, day, hour, count):
    """DeskMate 자기 창을 보던 틱. 분류가 있어도 뽑지 않는다."""
    from deskmate.models import Activity, Record

    times = [at(hour, 0, -day) + timedelta(seconds=7 + 120 * i) for i in range(count)]
    store.insert_records([Record(t, "msedge.exe", f"가짜 자기 창 {i}", "active", "own")
                          for i, t in enumerate(times)])
    store.add_activities([Activity(t, "study", None, 8) for t in times])
    store.add_judgments([(t, "study", None, 8, False) for t in times])
    return times


def test_only_recent_3_days(store, cfg, clock):
    from deskmate import labels
    from deskmate.store import to_text

    fill(store)
    own = seed_own(store, 1, 10, 30)
    future = seed(store, -1, 10, "study", 30)  # 만든 시각 뒤
    assert make(store, cfg, clock) == 200
    picked = {i["ts"] for i in labels.items(store)}
    assert all(SINCE <= ts <= UNTIL for ts in picked)
    assert not picked & {t.isoformat() for t in own + future}
    since, until = labels.period(store)
    assert (to_text(since), to_text(until)) == (SINCE, UNTIL)


def test_empty_cells_filled_from_others(store, cfg, clock):
    from deskmate import labels

    seed(store, 1, 1, "study", 150, step=5)
    seed(store, 1, 13, "rest", 150, step=5)
    assert make(store, cfg, clock) == 200
    counts = Counter(i["stratum"] for i in labels.items(store))
    assert counts == {"0/study": 100, "2/rest": 100}


def test_old_sample_replaced(store, cfg, clock):
    from deskmate import labels

    fill(store)
    (old,) = seed(store, 4, 10, "study", 1)
    store.add_labels([(old.isoformat(), "1/study", 1.0)])  # 예전 방식: 기간 기록 없음, 정답 없음
    assert make(store, cfg, clock) == 200
    first = labels.items(store)
    assert old.isoformat() not in {i["ts"] for i in first}
    assert make(store, cfg, clock) == 200 and labels.items(store) == first


def test_old_sample_with_answers_kept(store, cfg, clock):
    from deskmate import labels

    fill(store)
    (old,) = seed(store, 4, 10, "study", 1)
    store.add_labels([(old.isoformat(), "1/study", 1.0)])
    store.set_label(old.isoformat(), "study", None, old.isoformat())
    assert make(store, cfg, clock) == 1
    assert [i["ts"] for i in labels.items(store)] == [old.isoformat()]


def test_skip_refills_from_same_period(store, cfg, clock):
    from deskmate import labels

    fill(store)
    make(store, cfg, clock)
    before = {i["ts"] for i in labels.items(store)}
    clock.advance(5 * 86400)
    for hour in (1, 7, 13, 19):  # 새 3일에만 있는 틱
        for category in ("study", "rest", "away"):
            seed(store, -4, hour, category, 12)
    first = labels.items(store)[0]
    assert labels.answer(store, cfg, first["ts"], "skip", clock.now())
    (added,) = [i for i in labels.items(store) if i["ts"] not in before]
    assert SINCE <= added["ts"] <= UNTIL and added["stratum"] == first["stratum"]


def page(app, route="/label"):
    status, _, body = request(app, route=route)
    assert status == 200
    return body.decode()


def test_screen_flow_and_keys(app, store, cfg, clock):
    from deskmate import labels
    from deskmate.models import Record

    fill(store)
    make(store, cfg, clock)
    item = labels.items(store)[0]
    ts = datetime.fromisoformat(item["ts"])
    store.insert_records([
        Record(ts - timedelta(minutes=4, seconds=-7), "fakeapp.exe", "가짜 앞 창", "active", "input"),
        Record(ts - timedelta(minutes=6, seconds=-7), "fakeapp.exe", "가짜 먼 창", "active", "input"),
        Record(ts + timedelta(minutes=3, seconds=7), "fakeapp.exe", "비밀일기 메모", "active", "input")])
    text = page(app)
    assert f"({'월화수목금토일'[ts.weekday()]})" in text and f"{ts:%H:%M}" in text
    assert "가짜 앞 창" in text and "가짜 먼 창" not in text
    assert "비밀일기" not in text and "(기록 제외)" in text
    for key in "1230":
        assert f'data-key="{key}"' in text
    assert "0 / 200" in text and "checked" not in text and "selected" not in text
    request(app, "POST", "/label", token=app.token, ts=item["ts"], choice="rest")
    assert "1 / 200" in page(app)


def test_screen_hides_judgment_and_started(app, store, cfg, clock):
    from deskmate import labels, session

    key = add_todo(store)
    fill(store)
    make(store, cfg, clock)
    item = labels.items(store)[0]
    before = page(app)
    store.set_judged([item["ts"]], "task", key, "answer")
    session.start(store, key, clock.now())
    assert page(app) == before


def test_back(app, store, cfg, clock):
    from deskmate import labels

    fill(store)
    make(store, cfg, clock)
    a, b, c = labels.items(store)[:3]
    request(app, "POST", "/label", token=app.token, ts=a["ts"], choice="study")
    clock.advance(60)
    request(app, "POST", "/label", token=app.token, ts=b["ts"], choice="rest")
    assert f'value="{c["ts"]}"' in page(app)
    one, two = page(app, "/label?back=1"), page(app, "/label?back=2")
    assert f'value="{b["ts"]}"' in one and f'value="{c["ts"]}"' not in one
    assert f'value="{a["ts"]}"' in two
    request(app, "POST", "/label", token=app.token, ts=b["ts"], choice="away")
    assert labels.items(store)[1]["category"] == "away"
    assert f'value="{c["ts"]}"' in page(app)


def test_key_script():
    from deskmate import page as page_module

    assert "keydown" in page_module.SCRIPT and "Backspace" in page_module.SCRIPT
    assert page_module.POLICY.count(page_module._hash(page_module.SCRIPT)) == 1


def test_report_tells_how_sampled(store, cfg, clock):
    from deskmate import evaluate, labels

    fill(store)
    make(store, cfg, clock)
    first, second = labels.items(store)[:2]
    labels.answer(store, cfg, first["ts"], "study", clock.now())
    labels.answer(store, cfg, second["ts"], "skip", clock.now())
    text = evaluate.render(evaluate.report(store, cfg, clock.now()))
    assert "2026-11-30" in text and "2026-12-02" in text and "무작위" in text
    assert "모름 1개" in text and "칸별" in text
    assert "가짜 창" not in text
