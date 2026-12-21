"""40 — 데모 모드. 임시 폴더, 가짜 시계, 창, 알림, LLM 만 쓴다. 서버는 띄우지 않는다.

약속:
- demo.Demo(folder, now=None, ollama=False): .cfg .store .clock .app .opened .alerts,
  .scene("task"|"video"|"lecture"|"away"|"idle"), .run(분), .goto_routine(id),
  .tendencies() -> {"next"|"rest"|"risk"|"resume"|"routine:<id>": "less"|"base"|"more"}, .close()
- data/ 안의 폴더는 ValueError
- demo.serve(port, ollama) 를 `python -m deskmate demo [--port N] [--ollama]` 가 부른다
"""
import sys
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlencode

import pytest

from conftest import ROOT, T0

FORBIDDEN = tuple(str(ROOT / name).casefold() for name in ("config.toml", ".env", "data"))
_touched = []
_watching = []


def _hook(event, args):
    if _watching and event in ("open", "sqlite3.connect") and isinstance(args[0], (str, Path)):
        path = str(args[0]).casefold()
        if any(path == f or path.startswith(f + "\\") or path.startswith(f + "/")
               for f in FORBIDDEN):
            _touched.append(path)


sys.addaudithook(_hook)


@pytest.fixture
def demo(tmp_path):
    from deskmate.demo import Demo

    _touched.clear()
    _watching.append(True)
    built = Demo(tmp_path / "demo", now=T0)
    yield built
    built.close()
    _watching.clear()
    assert _touched == []


def get(demo, route="/"):
    status, _, body = demo.app.handle(
        "GET", route, {"Host": f"127.0.0.1:{demo.cfg.web_port}"}, b"")
    return status, body.decode()


def post(demo, route, **form):
    form.setdefault("token", demo.app.token)
    return demo.app.handle("POST", route, {"Host": f"127.0.0.1:{demo.cfg.web_port}"},
                           urlencode(form).encode())[0]


def activities(demo):
    return demo.store.activity_between(demo.clock.now() - timedelta(days=30), demo.clock.now())


def test_separate(demo, tmp_path):
    assert demo.cfg.data_dir == tmp_path / "demo"
    assert demo.cfg.browser_history_dirs == () and demo.cfg.search_folders == ()
    assert demo.cfg.web_port != 8765 and demo.cfg.lms_url.endswith(".invalid")


def test_refuses_real_data():
    from deskmate.demo import Demo

    for folder in (ROOT / "data", ROOT / "data" / "demo"):
        with pytest.raises(ValueError):
            Demo(folder, now=T0)


def test_three_weeks(demo):
    rows = activities(demo)
    assert (T0 - rows[0].ts).days >= 20
    assert {"task", "rest"} <= {r.category for r in rows}
    assert len(demo.store.visible_assignments()) >= 2
    kinds = {r["kind"] for r in demo.store.routines()}
    assert len(demo.store.routines()) >= 5 and {"todo", "program", "site"} <= kinds
    status, page = get(demo)
    assert status == 200 and "데모" in page and "맞다" in page


def test_scene_and_start(demo):
    demo.scene("task")
    demo.run(2)
    assert activities(demo)[-1].category == "task"
    key = activities(demo)[-1].todo_key
    demo.scene("idle")
    demo.run(1)
    assert post(demo, "/start", key=key) == 303
    assert demo.opened  # 실제로 열지 않고 목록에만
    assert "열었을 것" in get(demo)[1]


def test_suggestions_follow_reactions(demo):
    routine = next(r for r in demo.store.routines() if r["kind"] == "program")
    target = f"routine:{routine['id']}"
    assert post(demo, "/routine", id=routine["id"], answer="yes") == 303
    assert demo.tendencies()[target] == "base"
    for _ in range(3):
        assert post(demo, "/demo/routine", id=routine["id"]) == 303
        number = next(s["id"] for s in demo.store.suggestions(unanswered=True)
                      if s["target"] == target)
        assert post(demo, "/react", id=number, button="rest") == 303
    assert demo.alerts
    assert demo.tendencies()[target] == "less"
    assert "덜" in get(demo)[1]


def test_panel(demo):
    before = demo.clock.now()
    assert post(demo, "/demo/scene", scene="video") == 303
    assert post(demo, "/demo/run", minutes="3") == 303
    assert demo.clock.now() - before == timedelta(minutes=3)
    status, page = get(demo, "/demo/eval")
    assert status == 200 and "1 분류" in page
    assert post(demo, "/demo/scene", scene="party") == 400
    assert post(demo, "/demo/run", minutes="100000") == 400
    assert post(demo, "/demo/routine", id="999") == 404
    assert post(demo, "/demo/run", minutes="1", token="x") == 403
    assert demo.app.handle("GET", "/demo/eval", {"Host": "evil.example.com"}, b"")[0] == 403


def test_command_does_not_read_config(tmp_path, monkeypatch):
    from deskmate import __main__, demo

    broken = tmp_path / "config.toml"
    broken.write_text("이건 설정이 아님 = [", encoding="utf-8")
    monkeypatch.setattr(__main__, "CONFIG_PATH", broken)
    called = []
    monkeypatch.setattr(demo, "serve", lambda port, ollama: called.append((port, ollama)) or 0)
    assert __main__.main(["demo"]) == 0
    assert __main__.main(["demo", "--port", "0", "--ollama"]) == 0
    assert called == [(8766, False), (0, True)]
