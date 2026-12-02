"""요구사항 12, 13 — 할 일 목록.

함수 약속:
  add(store, title, due=None, kind="task", course=None) -> "my:<id>"
  edit(store, key, title=None, due=None, clear_due=False)
  delete(store, key)
  set_done(store, key, done, now)
  list_todos(store, include_done=False, now=None) -> key, title, due, done, submitted, online
  거부는 TodoError.
"""
from datetime import timedelta

import pytest

from conftest import T0
from lms_fakes import seed_assignment, seed_course


def _all(store, include_done=True):
    from deskmate.todos import list_todos

    return {i.key: i for i in list_todos(store, include_done=include_done, now=T0)}


@pytest.fixture
def seeded(data_dir, store):
    seed_course(data_dir)
    return data_dir


def test_add_edit_delete(store):
    """13-A, 12-B"""
    from deskmate import todos

    key = todos.add(store, "가짜 숙제", due="2026-12-10", course="가짜과목")
    event = todos.add(store, "가짜 약속", due="2026-12-11 15:00", kind="event")
    assert key.startswith("my:") and event != key
    assert _all(store)[key].due.isoformat() == "2026-12-10T23:59:00+09:00"
    assert _all(store)[event].due.isoformat() == "2026-12-11T15:00:00+09:00"

    todos.edit(store, key, title="바꾼 숙제")
    item = _all(store)[key]
    assert (item.title, item.due.day) == ("바꾼 숙제", 10)
    todos.edit(store, key, due="2026-12-12")
    assert _all(store)[key].due.day == 12
    todos.edit(store, key, clear_due=True)
    assert _all(store)[key].due is None

    todos.delete(store, key)
    assert list(_all(store)) == [event]


def test_deleted_id_not_reused(store):
    from deskmate import todos

    first = todos.add(store, "가짜 일")
    todos.set_done(store, first, True, T0)
    todos.delete(store, first)
    second = todos.add(store, "다른 일")

    assert second != first
    assert _all(store)[second].done is False


def test_lms_item_cannot_be_edited_or_deleted(seeded, store):
    """13-A"""
    from deskmate import todos

    seed_assignment(seeded, 11)
    with pytest.raises(todos.TodoError):
        todos.edit(store, "lms:11", title="x")
    with pytest.raises(todos.TodoError):
        todos.delete(store, "lms:11")
    assert _all(store)["lms:11"].title == "가짜 과제 11"


@pytest.mark.parametrize("key", ["my:999", "lms:999", "abc"])
def test_unknown_key_refused(store, key):
    from deskmate import todos

    with pytest.raises(todos.TodoError):
        todos.set_done(store, key, True, T0)


def test_one_list_sorted_by_due_and_none_last(seeded, store):
    """13-B, 12-C"""
    from deskmate import todos

    nodue = todos.add(store, "마감 없는 일")
    late = todos.add(store, "늦은 일", due="2026-12-20")
    seed_assignment(seeded, 11, due_at="2026-12-15T23:59:00+09:00")
    seed_assignment(seeded, 12, due_at=None)
    early = todos.add(store, "이른 일", due="2026-12-05")

    keys = [i.key for i in todos.list_todos(store, now=T0)]
    assert keys[:3] == [early, "lms:11", late]
    assert set(keys[3:]) == {nodue, "lms:12"}
    assert _all(store)["lms:12"].due is None


def test_done_and_undo_for_both(seeded, store):
    """13-B"""
    from deskmate import todos

    seed_assignment(seeded, 11)
    mine = todos.add(store, "가짜 일")
    for key in (mine, "lms:11"):
        todos.set_done(store, key, True, T0)
        assert _all(store)[key].done is True
        assert key not in _all(store, include_done=False)
        todos.set_done(store, key, False, T0 + timedelta(minutes=1))
        assert _all(store, include_done=False)[key].done is False


def test_submitted_or_excused_is_done(seeded, store):
    """13-C"""
    seed_assignment(seeded, 11, submitted=1, submitted_at="2026-12-01T10:00:00+09:00")
    seed_assignment(seeded, 12, excused=1)
    seed_assignment(seeded, 13)

    items = _all(store)
    assert [items[f"lms:{n}"].done for n in (11, 12, 13)] == [True, True, False]
    assert items["lms:12"].submitted is False


def test_offline_assignment_needs_manual_mark(seeded, store):
    """13-C, 13-E"""
    from deskmate import todos

    seed_assignment(seeded, 11, online=0, submitted=1,
                    graded_at="2026-12-01T10:00:00+09:00")
    item = _all(store)["lms:11"]
    assert (item.online, item.submitted, item.done) == (False, True, False)

    todos.set_done(store, "lms:11", True, T0)
    assert _all(store)["lms:11"].done is True


@pytest.mark.parametrize("column", ["submitted_at", "graded_at"])
@pytest.mark.parametrize("minutes, expected", [(60, True), (-60, False)])
def test_newer_submission_wins_over_manual_mark(seeded, store, column, minutes, expected):
    """13-F: submitted_at 이 없는 채점 과제는 graded_at 으로 비교한다."""
    from deskmate import todos

    seed_assignment(seeded, 11, submitted=1,
                    **{column: (T0 + timedelta(minutes=minutes)).isoformat()})
    todos.set_done(store, "lms:11", False, T0)

    assert _all(store)["lms:11"].done is expected


def test_inactive_course_hidden(seeded, store):
    """10-H: 직접 넣은 일은 과목 이름이 같아도 숨기지 않는다."""
    from deskmate import todos

    seed_course(seeded, id=2, name="지난과목", active=0)
    seed_assignment(seeded, 11)
    seed_assignment(seeded, 21, course_id=2)
    mine = todos.add(store, "가짜 일", course="지난과목")

    assert set(_all(store)) == {"lms:11", mine}
    assert set(_all(store, include_done=False)) == {"lms:11", mine}


def test_gone_hidden(seeded, store):
    """13-G"""
    seed_assignment(seeded, 11, gone=1)
    assert _all(store) == {}


def test_long_overdue_hidden_unless_all(seeded, store):
    """13-H: 마감이 7일 넘게 지난 미완료 항목은 기본 목록에서 숨는다."""
    from deskmate import todos

    week = T0 - timedelta(days=7)
    seed_assignment(seeded, 11, due_at=(week - timedelta(seconds=1)).isoformat())
    seed_assignment(seeded, 12, due_at=week.isoformat())
    seed_assignment(seeded, 13, due_at=None)
    old = todos.add(store, "오래된 일", due="2026-11-01")
    event = todos.add(store, "지난 약속", due="2026-11-01", kind="event")

    assert set(_all(store, include_done=False)) == {"lms:12", "lms:13"}
    assert set(_all(store)) == {"lms:11", "lms:12", "lms:13", old, event}
