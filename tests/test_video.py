"""영상용 데모 (PLAN.md ⑰). 가짜 시계, 실행기, 알림만 쓴다. 서버와 창은 띄우지 않는다.

약속:
- video.Video(folder, clock, open_target, notify): .store .cfg .app .files(데모 파일 폴더)
  .scene("plan"|"resume"|"routine"|"similar"|"finish"|"first"), .pulse(), .open(대상, 프로그램), .close()
- video.PAGES: 열 수 있는 공개 주소
"""
import os
import sys
from pathlib import Path
from urllib.parse import urlencode

import pytest

from conftest import ROOT, FakeClock

FORBIDDEN = tuple(str(ROOT / name).casefold() for name in ("config.toml", ".env", "data"))
_touched, _watching = [], []


def _hook(event, args):
    if _watching and event in ("open", "sqlite3.connect") and isinstance(args[0], (str, Path)):
        path = str(args[0]).casefold()
        if any(path == f or path.startswith(f + "\\") or path.startswith(f + "/")
               for f in FORBIDDEN):
            _touched.append(path)


sys.addaudithook(_hook)


class Case:
    def __init__(self, folder):
        from deskmate.video import Video

        self.opened, self.sent = [], []
        self.clock = FakeClock()
        self.video = Video(folder, self.clock, lambda target, program=None:
                           self.opened.append(str(target)), self.sent.append)

    def key(self, title):
        from deskmate import todos

        return next(t.key for t in todos.list_todos(self.video.store, now=self.clock.now())
                    if t.title == title)

    def get(self, route="/"):
        app = self.video.app
        status, _, body = app.handle("GET", route, {"Host": f"127.0.0.1:{app.cfg.web_port}"}, b"")
        assert status == 200
        return body.decode()

    def post(self, route, **form):
        app = self.video.app
        form.setdefault("token", app.token)
        return app.handle("POST", route, {"Host": f"127.0.0.1:{app.cfg.web_port}"},
                          urlencode(form).encode())[0]

    def names(self):
        return {os.path.basename(t) for t in self.opened}

    def badge(self):
        from deskmate import mini

        return mini.badge(self.video.store, self.clock.now())


@pytest.fixture
def case(tmp_path):
    _touched.clear()
    _watching.append(True)
    built = Case(tmp_path / "demo")
    yield built
    built.video.close()
    _watching.clear()
    assert _touched == []


def test_files_and_todos(case):
    """1"""
    from deskmate import todos

    assert {p.suffix for p in case.video.files.iterdir()} >= {".pdf", ".docx", ".txt"}
    titles = {t.title for t in todos.list_todos(case.video.store, now=case.clock.now())}
    assert {"이산구조 과제 3", "영어 에세이"} <= titles and 3 <= len(titles) <= 4
    assert case.video.cfg.web_port != 8765 and case.video.cfg.browser_history_dirs == ()


def test_refuses_real_data():
    from deskmate.video import Video

    with pytest.raises(ValueError):
        Video(ROOT / "data" / "video", FakeClock(), lambda *a: None, lambda *a: None)


@pytest.mark.parametrize("again", [1, 2])
def test_plan_turns_on(case, again):
    """2"""
    for _ in range(again):
        case.opened.clear(), case.sent.clear()
        case.video.scene("plan")
    assert "이산구조 과제 3.pdf" in case.names()
    assert case.sent == ["이산구조 과제 3 켰음 [취소]"]
    assert "취소" in case.get()


def test_resume(case):
    """2"""
    case.video.scene("resume")
    assert case.sent == ["아까 하던 영어 에세이 이어서 할까요?"] and case.badge() == 1
    number = case.video.store.suggestions(unanswered=True)[-1]["id"]
    assert case.post("/react", id=number, button="start") == 303
    assert "영어 에세이 초안.docx" in case.names()


def test_routine_question(case):
    """2"""
    case.video.scene("routine")
    text = case.get()
    assert "물어볼 게 있어요, 반복 일" in text and "맞다" in text


def test_similar_name(case):
    """2"""
    case.video.scene("similar")
    app = case.video.app
    body = urlencode({"token": app.token, "key": case.key("이산구조 과제 4")}).encode()
    status, _, page = app.handle("POST", "/start",
                                 {"Host": f"127.0.0.1:{app.cfg.web_port}"}, body)
    assert status == 200 and "비슷해 보여요" in page.decode()


def test_suggestion_after_finish(case):
    """2"""
    case.video.scene("finish")
    case.video.pulse()
    assert case.sent == [] and case.badge() == 0
    assert case.post("/finish", key=case.key("영어 에세이")) == 303
    case.clock.advance(1)
    case.video.pulse()
    assert case.sent == ["지금 이산구조 과제 3 할까요?"] and case.badge() == 1


def test_first_start_estimates(case):
    """2"""
    case.video.scene("first")
    assert case.post("/start", key=case.key("이산구조 퀴즈 준비")) == 303
    assert "추정으로 3개 열음" in case.get()
    assert "이산구조 강의 노트.txt" in case.names()


def test_opens_only_demo_things(case, tmp_path):
    """3"""
    from deskmate.video import PAGES

    outside = tmp_path / "outside.txt"
    outside.write_text("x")
    for target in (str(outside), "https://example.com/other",
                   str(case.video.files / ".." / ".." / "outside.txt")):
        with pytest.raises(ValueError):
            case.video.open(target)
    case.video.open(PAGES[0])
    case.video.open(str(next(case.video.files.iterdir())))
    assert len(case.opened) == 2


def test_panel(case):
    """2"""
    text = case.get("/video/panel")
    assert all(f'value="{name}"' in text for name in
               ("plan", "resume", "routine", "similar", "finish", "first"))
    assert case.post("/video/scene", scene="routine") == 303
    assert case.post("/video/scene", scene="party") == 400
    assert case.post("/video/scene", scene="plan", token="x") == 403
    assert "조작판" not in case.get()  # 메인 창(영상에 나오는 화면)에는 없다


def test_turn_off(case):
    """2: 조작판 버튼이나 끄기 명령으로 끝낸다."""
    from deskmate.video import request_stop

    assert not case.video.stopping()
    assert case.post("/video/off") == 303 and case.video.stopping()
    case.video.clear_stop()
    request_stop(case.video.folder)
    assert case.video.stopping()
    assert "데모 끄기" in case.get("/video/panel")


def test_all_todos_shown(case):
    """1: 접힌 "길게 하는 일" 칸에 들어가면 영상에서 안 보인다."""
    page = case.get()
    assert all(name in page for name in ("이산구조 과제 3", "영어 에세이", "이산구조 과제 4",
                                         "이산구조 퀴즈 준비"))
