"""캘린더 창 (PLAN.md ③). T0 = 2026-12-02(수) 10:00. 가짜 데이터만.

약속: GET /calendar, /calendar/YYYY-MM, /calendar/YYYY-MM-DD(그날 선택). 날 칸은 <td data-day="YYYY-MM-DD">,
오늘은 class="today", 선택한 날은 data-pick. 칸 안에는 날짜와 <i class="dot [urgent|done]"> 점만.
선택한 날 목록은 <ul class="daylist"> 의 <li class="todo [done]">. [시작]은 POST /start (back=calendar/YYYY-MM-DD).
POST /calendar/done (on=0|1). 매일과 평일 반복 일은 <p class="everyday">.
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


def switch_of(text):
    return re.search(r'<button class="switch[^>]*><span class="name">완료 보기</span>', text)[0]


def is_selected(text, day):
    return bool(re.search(rf'<td data-day="{day}"[^>]*data-pick', text))


def add(store, title, due, course=None):
    from deskmate import todos

    return todos.add(store, title, due=due, course=course)


def test_month(app, store):
    store.set_setting("theme", "lime")
    text = get(app)
    assert "<title>DeskMate</title>" in text and 'data-theme="lime"' in text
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


def daylist(text):
    found = re.search(r'<ul class="daylist">(.*?)</ul>', text, re.S)
    return found[1] if found else ""


def test_other_months(app, store):
    add(store, "가짜 새해 과제", "2027-01-03T23:59")
    text = get(app, "/calendar/2027-01")
    assert "2027년 1월" in text and cell(text, "2027-01-03").count('class="dot') == 1
    assert "가짜 새해 과제" not in text                    # 1일이 선택돼 있다
    assert "가짜 새해 과제" in daylist(get(app, "/calendar/2027-01-03"))
    assert 'href="/calendar/2026-12"' in text and 'class="today"' not in text
    assert "가짜 새해 과제" not in get(app)
    for bad in ("/calendar/2026-13", "/calendar/abc", "/calendar/1-1", "/calendar/9999-12",
                "/calendar/2026-12-32", "/calendar/2026-02-30", "/calendar/2026-1-05"):
        assert request(app, "GET", bad)[0] == 404, bad


def test_cells_have_only_dots(app, store, cfg, clock):
    from dataclasses import replace

    from deskmate import todos

    app.cfg = replace(cfg, exclude_words=("가짜금지어",))
    for n in range(6):
        add(store, f"가짜 일 {n}", "2026-12-08T23:59")
    done = add(store, "가짜 끝낸 일", "2026-12-09T23:59")
    todos.set_done(store, done, True, clock.now())
    add(store, "가짜 급한 일", "2026-12-02T23:00")
    add(store, "가짜가짜금지어 일", "2026-12-10T23:59")
    text = get(app)
    busy = cell(text, "2026-12-08")
    assert busy.count('class="dot') == 4 and "+2" in busy
    assert "가짜 일" not in busy and "<form" not in busy and "<button" not in busy
    assert 'class="dot done' in cell(text, "2026-12-09")
    assert 'class="dot urgent' in cell(text, "2026-12-02")
    assert "urgent" not in busy
    assert "가짜금지어" not in get(app, "/calendar/2026-12-10")


def test_day_list(app, store):
    key = add(store, "가짜 <마감> 일", "2026-12-08T23:59", course="가짜과목A")
    add(store, "가짜 다른 날", "2026-12-09T23:59")
    default = get(app)
    assert is_selected(default, "2026-12-02") and "가짜 <마감>" not in default
    text = get(app, "/calendar/2026-12-08")
    assert is_selected(text, "2026-12-08") and not is_selected(text, "2026-12-02")
    assert len(re.findall(r'<td data-day="[^"]*"[^>]*data-pick', text)) == 1
    rows = re.findall(r'<li class="todo[^"]*">.*?</li>', daylist(text), re.S)
    assert len(rows) == 1 and "&lt;마감&gt;" in rows[0] and "D-6" in rows[0] and "가짜과목A" in rows[0]
    assert 'action="/start"' in rows[0] and f'value="{key}"' in rows[0]
    assert "가짜 다른 날" not in text


def test_done_view(app, store, clock):
    from deskmate import todos

    done = add(store, "가짜 끝낸 일", "2026-12-09T23:59")
    todos.set_done(store, done, True, clock.now())
    text = get(app, "/calendar/2026-12-09")
    assert 'aria-checked="true"' in switch_of(text) and 'class="dot done' in cell(text, "2026-12-09")
    row = re.search(r'<li class="todo done">.*?</li>', daylist(text), re.S)[0]
    assert "가짜 끝낸 일" in row and 'action="/start"' not in row
    assert post(app, "/calendar/done", on="0", back="calendar/2026-12-09") == 303
    text = get(app, "/calendar/2026-12-09")
    assert 'aria-checked="false"' in switch_of(text) and "dot" not in cell(text, "2026-12-09")
    assert "가짜 끝낸 일" not in text and 'aria-checked="false"' in switch_of(get(app))
    assert post(app, "/calendar/done", on="1") == 303 and 'aria-checked="true"' in switch_of(get(app))
    assert post(app, "/calendar/done", on="x") == 400


def test_routines(app, store):
    store.add_routine(routine_row(id=1, value="fakeweekly.exe", unit="weekly", weekday=0))
    store.add_routine(routine_row(id=2, value="fakedaily.exe", unit="daily"))
    store.add_routine(routine_row(id=3, value="fakeno.exe", unit="daily", answer=0, active=0))
    text = get(app, "/calendar/2026-12-07")
    assert "fakeweekly.exe" in daylist(text) and "fakeweekly.exe" not in cell(text, "2026-12-07")
    assert "fakeweekly.exe" not in daylist(get(app, "/calendar/2026-12-08"))
    table = re.search(r"<table.*?</table>", text, re.S)[0]
    assert "fakeweekly.exe" not in table and "fakedaily.exe" not in table and "fakeno.exe" not in text
    below = re.search(r'<p class="everyday">(.*?)</p>', text, re.S)[1]
    assert "매일" in below and "fakedaily.exe" in below


def test_press_deadline_starts(app, store):
    key = add(store, "가짜 마감 일", "2026-12-08T23:59")
    page = get(app, "/calendar/2026-12-08")
    assert 'action="/start"' in daylist(page) and 'action="/start"' not in cell(page, "2026-12-08")
    assert post(app, "/start", key=key, token="x") == 403 and started(store) is None
    status, headers, _ = request(app, "POST", "/start", token=app.token, key=key,
                                 back="calendar/2026-12-08")
    assert status == 303 and headers["Location"] == "/calendar/2026-12-08"
    assert started(store) == key
    status, headers, _ = request(app, "POST", "/start", token=app.token, key=key,
                                 back="https://example.invalid/")
    assert headers["Location"] == "/"


@pytest.mark.parametrize("route", ["/calendar", "/screentime"])
def test_host_checked(app, route):
    assert app.handle("GET", route, {"Host": "evil.example"}, b"")[0] == 403
