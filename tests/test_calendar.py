"""캘린더 창 (PLAN.md ③). T0 = 2026-12-02(수) 10:00. 가짜 데이터만.

약속: GET /calendar, /calendar/YYYY-MM. 날 칸은 <td data-day="YYYY-MM-DD">, 오늘은 class="today".
마감은 POST /start (back=calendar/YYYY-MM). 매일·평일 반복 일은 <p class="everyday">.
"""
import re

import pytest

from stage3 import started
from stage5 import routine_row
from test_edit import app, post, request  # noqa: F401  (app 은 fixture)


def get(app, route="/calendar"):
    status, _, body = request(app, "GET", route)
    assert status == 200
    return body.decode("utf-8")


def cell(text, day):
    return re.search(rf'<td data-day="{day}"[^>]*>(.*?)</td>', text, re.S)[1]


def add(store, title, due, course=None):
    from deskmate import todos

    return todos.add(store, title, due=due, course=course)


def test_month(app, store):
    store.set_setting("theme", "lime")
    text = get(app)
    assert "<title>DeskMate 캘린더</title>" in text and 'data-theme="lime"' in text
    assert "2026년 12월" in text and "data-state" not in text
    days = re.findall(r'<td data-day="(\d{4}-\d\d-\d\d)"', text)
    assert days[0] == "2026-12-01" and days[-1] == "2026-12-31" and len(days) == 31
    first_row = re.search(r"<tr><td.*?</tr>", text, re.S)[0]
    assert first_row.count("<td") == 7 and first_row.index("2026-12-01") > first_row.index("<td")
    assert re.search(r'<td data-day="2026-12-02" class="today"', text)
    assert 'href="/calendar/2026-11"' in text and 'href="/calendar/2027-01"' in text
    style = re.search(r"<style>(.*?)</style>", text, re.S)[1]
    assert re.search(r"\.today\{[^}]*background:var\(--button\)", style)
    assert " style=" not in text


def test_other_months(app, store):
    add(store, "가짜 새해 과제", "2027-01-03T23:59")
    text = get(app, "/calendar/2027-01")
    assert "2027년 1월" in text and "가짜 새해 과제" in cell(text, "2027-01-03")
    assert 'href="/calendar/2026-12"' in text and 'class="today"' not in text
    assert "가짜 새해 과제" not in get(app)
    for bad in ("/calendar/2026-13", "/calendar/abc", "/calendar/1-1", "/calendar/9999-12"):
        assert request(app, "GET", bad)[0] == 404, bad


def test_entries(app, store, cfg, clock):
    from dataclasses import replace

    from deskmate import todos

    cfg = app.cfg = replace(cfg, exclude_words=("가짜금지어",))
    for name in ("가짜 <가>", "가짜 나", "가짜 다"):
        add(store, name, "2026-12-08T23:59")
    done = add(store, "가짜 끝낸 일", "2026-12-09T23:59")
    todos.set_done(store, done, True, clock.now())
    add(store, f"가짜 {cfg.exclude_words[0]} 일", "2026-12-10T23:59")
    text = get(app)
    busy = cell(text, "2026-12-08")
    assert "&lt;가&gt;" in busy and ">+1</summary>" in busy and "가짜 <가>" not in text
    assert busy.index("<details") > busy.index("가짜 나")
    ended = cell(text, "2026-12-09")
    assert "<s>가짜 끝낸 일</s>" in ended and "<form" not in ended
    assert cfg.exclude_words[0] not in text


def test_routines(app, store):
    store.add_routine(routine_row(id=1, value="fakeweekly.exe", unit="weekly", weekday=0))
    store.add_routine(routine_row(id=2, value="fakedaily.exe", unit="daily"))
    store.add_routine(routine_row(id=3, value="fakeno.exe", unit="daily", answer=0, active=0))
    text = get(app)
    for day in (7, 14, 21, 28):
        assert "fakeweekly.exe" in cell(text, f"2026-12-{day:02d}")
    assert "fakeweekly.exe" not in cell(text, "2026-12-08")
    table = re.search(r"<table.*?</table>", text, re.S)[0]
    assert "fakedaily.exe" not in table and "fakeno.exe" not in text
    below = re.search(r'<p class="everyday">(.*?)</p>', text, re.S)[1]
    assert "매일" in below and "fakedaily.exe" in below


def test_press_deadline_starts(app, store):
    key = add(store, "가짜 마감 일", "2026-12-08T23:59")
    found = cell(get(app), "2026-12-08")
    assert 'action="/start"' in found and f'value="{key}"' in found
    assert post(app, "/start", key=key, token="x") == 403 and started(store) is None
    status, headers, _ = request(app, "POST", "/start", token=app.token, key=key,
                                 back="calendar/2026-12")
    assert status == 303 and headers["Location"] == "/calendar/2026-12"
    assert started(store) == key
    status, headers, _ = request(app, "POST", "/start", token=app.token, key=key,
                                 back="https://example.invalid/")
    assert headers["Location"] == "/"


@pytest.mark.parametrize("route", ["/calendar", "/screentime"])
def test_host_checked(app, route):
    assert app.handle("GET", route, {"Host": "evil.example"}, b"")[0] == 403
