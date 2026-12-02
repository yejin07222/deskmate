"""요구사항 13 — 명령줄. 패키지를 임시 폴더에 복사해 실행한다."""
import pytest

from lms_fakes import copy_project, run_cli, seed_assignment, seed_course


@pytest.fixture
def project(tmp_path):
    from deskmate.store import Store

    project = copy_project(tmp_path)
    Store.open(project / "data").close()
    return project


def _ok(project, *args):
    result = run_cli(project, *args)
    assert result.returncode == 0, result.stderr
    return result.stdout


def _line(output, text):
    (line,) = [line for line in output.splitlines() if text in line]
    return line


def test_add_edit_done_undo_delete(project):
    """13-A, 13-B"""
    seed_course(project / "data")
    seed_assignment(project / "data", 123, name="가짜보고서")
    _ok(project, "todo", "add", "가짜숙제", "--due", "2026-12-05", "--course", "가짜과목A")

    out = _ok(project, "todo", "list")
    assert out.index("가짜숙제") < out.index("가짜보고서")
    assert "my:1" in _line(out, "가짜숙제")
    assert "lms:123" in _line(out, "가짜보고서")

    for key, title in (("my:1", "가짜숙제"), ("lms:123", "가짜보고서")):
        _ok(project, "todo", "done", key)
        assert title not in _ok(project, "todo", "list")
        assert title in _ok(project, "todo", "list", "--all")
        _ok(project, "todo", "undo", key)
        assert title in _ok(project, "todo", "list")

    _ok(project, "todo", "edit", "my:1", "--title", "바꾼숙제", "--no-due")
    assert "마감 없음" in _line(_ok(project, "todo", "list"), "바꾼숙제")
    _ok(project, "todo", "delete", "my:1")
    assert "바꾼숙제" not in _ok(project, "todo", "list", "--all")


def test_offline_assignment_is_marked(project):
    """13-E"""
    seed_course(project / "data")
    seed_assignment(project / "data", 123, name="가짜종이과제", online=0, submitted=1)

    assert "온라인 제출 없음" in _line(_ok(project, "todo", "list"), "가짜종이과제")


def test_lms_item_refused_without_traceback(project):
    """13-A"""
    seed_course(project / "data")
    seed_assignment(project / "data", 123)

    for args in (("delete", "lms:123"), ("edit", "lms:123", "--title", "x")):
        result = run_cli(project, "todo", *args)
        assert result.returncode == 1, result.stderr
        assert "Traceback" not in result.stderr
