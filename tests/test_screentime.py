"""스크린타임 창 (PLAN.md ③). 손으로 계산한 작은 데이터. T0 = 2026-12-02(수) 10:00.

약속: GET /screentime (오늘), /screentime/week (월요일부터). 막대 줄은
<li data-kind="todo|category|program" data-name="...">…<span class="time">시간</span>…</li>
"""
import re
from datetime import timedelta

from stage5 import at, seed_activity
from test_edit import app, request  # noqa: F401  (app 은 fixture)


def get(app, route="/screentime"):
    status, _, body = request(app, "GET", route)
    assert status == 200
    return body.decode("utf-8")


def bars(text, kind):
    return {name: time for name, time in re.findall(
        rf'<li data-kind="{kind}" data-name="([^"]*)">.*?<span class="time">([^<]*)</span>',
        text, re.S)}


def seed(store):
    app_ = dict(app="fakeword.exe", title="가짜 비밀 제목")
    seed_activity(store, at(23, day=-3), 40, "study", **app_)   # 일요일: 지난주
    seed_activity(store, at(12, day=-2), 30, "study", **app_)   # 월
    seed_activity(store, at(7), 60, "task", "my:1", **app_)
    seed_activity(store, at(8), 15, "rest", app="fakevideo.exe", title="가짜 영상")
    seed_activity(store, at(8, 30), 10, "away", presence="away", **app_)
    seed_activity(store, at(9), 5, None, app="", title=None, presence="excluded")
    seed_activity(store, at(9, 30), 7, None, app="", title=None)  # DeskMate 를 보던 시간
    seed_activity(store, at(11), 20, "task", "my:1", **app_)  # 아직 오지 않은 시각


def test_day(app, store):
    seed(store)
    text = get(app)
    assert "<title>DeskMate</title>" in text and "data-state" not in text
    assert bars(text, "todo") == {"지운 할 일": "1시간"}  # my:1 은 목록에 없다
    assert bars(text, "category") == {"휴식": "15분", "자리 비움": "10분"}
    assert "기록 제외" not in text and "▸ 프로그램별 보기</summary>" in text
    assert text.index('data-kind="program"') > text.index("<details")
    assert bars(text, "program") == {"fakeword": "1시간", "fakevideo": "15분"}
    assert "가짜 비밀 제목" not in text and "가짜 영상" not in text and " style=" not in text
    assert re.search(r'class="bar rest w\d+"', text)
    assert 'href="/screentime/week"' in text


def test_week(app, store):
    seed(store)
    text = get(app, "/screentime/week")
    assert bars(text, "category")["그냥 공부"] == "30분"
    assert bars(text, "program")["fakeword"] == "1시간 30분"
    assert 'href="/screentime"' in text


def test_rest_of_programs(app, store):
    for n in range(10):
        seed_activity(store, at(9) - timedelta(minutes=20 * n), 10 - n, "study",
                      app=f"fake{n}.exe", title="가짜")
    programs = bars(get(app), "program")
    assert len(programs) == 9 and programs["그 밖"] == "3분" and "fake9" not in programs


def test_empty(app):
    assert "기록 없음" in get(app)


def test_by_todo(app, store):
    from deskmate import todos

    key = todos.add(store, "가짜 <긴> 과제 이름")
    quick = todos.add(store, "그냥 공부", kind=todos.TEMP)
    seed_activity(store, at(7), 20, "task", key, app="fake.exe", title="가짜")
    seed_activity(store, at(8), 10, "task", quick, app="fake.exe", title="가짜")
    seed_activity(store, at(8, 30), 5, "study", app="fake.exe", title="가짜")
    seed_activity(store, at(9), 3, None, app="fake.exe", title="가짜")
    text = get(app)
    assert bars(text, "todo") == {"가짜 &lt;긴&gt; 과제 이름": "20분"}
    assert bars(text, "category") == {"그냥 공부": "15분", "분류 못 함": "3분"}
