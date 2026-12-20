"""처음 하는 일도 열어 주기 (PLAN.md ⑮). 가짜 데이터만. 실제 폴더와 최근 파일은 읽지 않는다.

약속: web.App(..., guess=() -> [(경로, 수정 시각)]), store.guessed(launch_id) -> {(종류, 값)},
estimate.candidates(recent, folders) -> [(경로, 수정 시각)]
"""
import os
from datetime import timedelta

import pytest

from conftest import T0, db_bytes
from stage3 import Opener
from stage5 import config, rows
from ui_helpers import get, press

COURSE = "가짜자료구조(01)"


def files(tmp_path, *names):
    """뒤에 적은 것이 더 최근."""
    found = []
    for number, name in enumerate(names):
        path = tmp_path / name
        path.write_text("x", encoding="utf-8")
        found.append((str(path), 1000.0 + number))
    return found


@pytest.fixture
def made(store, data_dir, clock, tmp_path):
    from deskmate import web

    listed = files(tmp_path, "가짜자료구조 1주.pdf", "트리순회 정리.hwp", "트리순회 메모.txt",
                   "트리순회 과제.docx", "무관한 파일.pdf", "트리순회 설치.exe",
                   "트리순회 비밀일기.pdf")
    opener = Opener()
    app = web.App(store, config(data_dir, exclude_words=("비밀일기",)), clock, opener,
                  lambda: (), guess=lambda: listed)
    return app, opener, tmp_path


def add(store, title="트리순회 과제 3", course=COURSE):
    from deskmate import todos

    return todos.add(store, title, course=course)


def teach(store, tmp_path, clock):
    """같은 과목의 다른 할 일이 프로그램과 웹을 배웠다."""
    from stage5 import seed_activity

    other = add(store, "가짜 예전 실습")
    exe = tmp_path / "study.exe"
    exe.write_text("x")
    from deskmate.models import Window

    window = Window("study.exe", str(exe), "가짜 공부 프로그램")
    start = clock.now() - timedelta(days=1)
    store.track_windows([(window, None)], start, 15)
    seed_activity(store, start + timedelta(minutes=5), 5, "task", other, app="study.exe",
                  title="가짜 공부 프로그램")
    for number in range(15):  # 1분 넘게 봐야 배운다
        store.see_web_tab(other, "whale.exe", "가짜 강의 페이지", "front",
                          start + timedelta(seconds=60 + 5 * number), 10)
    for tab in store.web_tabs(other):
        store.set_web_tab_url(tab["id"], "https://example.com/lecture")
    return other


def request_start(app, key):
    from urllib.parse import urlencode

    headers = {"Host": f"127.0.0.1:{app.cfg.web_port}"}
    body = urlencode({"token": app.token, "key": key}).encode()
    assert app.handle("POST", "/start", headers, body)[0] == 303
    return get(app, "/")


def opened(opener):
    return [os.path.basename(str(t[0] if isinstance(t, tuple) else t)) for t in opener.opened]


def test_opens_recent_named_files(made, store):
    """1, 3: 과목 이름이나 핵심 단어가 든 것, 최근 3개. exe 와 제외 단어는 뺀다."""
    app, opener, _ = made
    key = add(store)
    text = request_start(app, key)
    assert sorted(opened(opener)) == sorted(["트리순회 과제.docx", "트리순회 메모.txt",
                                             "트리순회 정리.hwp"])
    assert "트리순회 과제 3 시작, 추정으로 3개 열음" in text
    (launch,) = store.launches()
    assert {kind for kind, _ in store.guessed(launch["id"])} == {"file"}
    assert len(store.guessed(launch["id"])) == 3


def test_same_course_programs(made, store, clock):
    """1"""
    app, opener, folder = made
    teach(store, folder, clock)
    key = add(store, "가짜 첫 일")
    request_start(app, key)
    assert "study.exe" in opened(opener)
    assert any(isinstance(t, tuple) and t[0] == "https://example.com/lecture"
               for t in opener.opened)
    (launch,) = [r for r in store.launches() if r["todo_key"] == key]
    assert ("program", "study.exe") in store.guessed(launch["id"])


def test_nothing_to_guess(made, store):
    """2"""
    app, opener, _ = made
    key = add(store, "과제 3", course=None)
    text = request_start(app, key)
    assert opener.opened == [] and "열 창 없음" in text


def test_learned_is_not_guessed(made, store, clock):
    """2"""
    app, opener, folder = made
    key = add(store)
    own = folder / "learned.pdf"
    own.write_text("x")
    store.save_file("learned.pdf", str(own), clock.now())
    store.link_file(key, "learned.pdf", clock.now())
    request_start(app, key)
    assert opened(opener) == ["learned.pdf"]
    assert store.guessed(store.launches()[0]["id"]) == set()


def test_chips_and_remove(made, store):
    """3"""
    app, _, _ = made
    key = add(store)
    text = get(app, "/")
    assert "트리순회 메모.txt<small>추정</small>" in text and "비밀일기" not in text
    assert press(app, text, r'aria-label="빼기"') == 303
    after = get(app, "/")
    assert after.count("<small>추정</small>") == 2 and key


def test_names_stay_local(made, store, data_dir):
    """4"""
    app, _, _ = made
    request_start(app, add(store))
    stored = [tuple(r) for r in rows(data_dir, "decisions", "observed, reason")]
    stored += [tuple(r) for r in rows(data_dir, "events", "kind, detail")]
    assert "트리순회 메모" not in str(stored)


def test_candidates(tmp_path):
    """1: 최근 파일과 폴더를 합친다. 숨김 이름은 뺀다."""
    from deskmate import estimate

    listed = files(tmp_path, "a.pdf", ".hidden.pdf")
    recent = [("C:/x/b.pdf", T0)]
    got = dict(estimate.candidates(recent, [str(tmp_path)]))
    assert str(tmp_path / "a.pdf") in got and "C:/x/b.pdf" in got
    assert listed[1][0] not in got
