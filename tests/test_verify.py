"""44 — /verify 의 검사 함수. 서버를 띄우지 않고 app.handle 로 요청한다.

약속:
- scripts/verify.py: run(demo, request) -> [(이름, 통과, 설명)], report(results) -> 종료 코드
  request(method, path, form dict | None) -> (상태 코드, 본문 str)
- .claude/skills/verify/SKILL.md 가 그 스크립트를 부른다
"""
import importlib.util
from urllib.parse import urlencode

import pytest

from conftest import ROOT, T0


def load():
    spec = importlib.util.spec_from_file_location("deskmate_verify", ROOT / "scripts/verify.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def demo(tmp_path):
    from deskmate.demo import Demo

    built = Demo(tmp_path / "demo", now=T0)
    yield built
    built.close()


def requester(demo):
    def request(method, path, form=None):
        status, _, body = demo.app.handle(
            method, path, {"Host": f"127.0.0.1:{demo.cfg.web_port}"},
            urlencode(form or {}).encode())
        return status, body.decode()
    return request


def test_all_pass(demo, capsys):
    verify = load()
    results = verify.run(demo, requester(demo))
    assert [r for r in results if not r[1]] == []
    names = " ".join(name for name, _, _ in results)
    for flow in ("할 일", "분류", "반복 일", "제안", "이어하기", "되묻기", "결정 기록",
                 "정답", "평가"):
        assert flow in names
    assert verify.report(results) == 0
    assert "통과" in capsys.readouterr().out


def test_broken_fails(demo, monkeypatch, capsys):
    from deskmate import coach

    verify = load()
    monkeypatch.setattr(coach, "react", lambda *a, **k: False)
    results = verify.run(demo, requester(demo))
    failed = [name for name, ok, _ in results if not ok]
    assert any("제안" in name for name in failed)
    assert verify.report(results) == 1
    assert "실패" in capsys.readouterr().out


def test_skill():
    text = (ROOT / ".claude/skills/verify/SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---") and "name: verify" in text and "description:" in text
    assert "scripts/py.sh scripts/verify.py" in text and "data/" in text
