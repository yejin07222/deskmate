"""요구사항 10, 12, 13 — 동기화. 가짜 응답만 쓴다."""
from datetime import timedelta

import pytest

from conftest import T0, db_bytes
from lms_fakes import (TOKEN, FakeCanvas, announcement, assignment, client, copy_project,
                       query, run_cli)


def _sync(fake, store, now=T0):
    """실패한 과목 이름 목록을 돌려받는다."""
    from deskmate.lms_sync import sync

    return sync(client(fake), store, now)


def _row(data_dir, id, columns):
    (row,) = query(data_dir, f"SELECT {columns} FROM assignments WHERE id = ?", (id,))
    return row


def _item(store, key):
    from deskmate.todos import list_todos

    (item,) = [i for i in list_todos(store, include_done=True) if i.key == key]
    return item


def test_saves_courses_assignments_announcements(data_dir, store):
    """10-A, 12-A"""
    fake = FakeCanvas()
    fake.assignments[1] = [assignment(11, "가짜 보고서", state="submitted",
                                      submitted_at="2026-12-01T15:00:00Z")]
    fake.announcements = [announcement(31, 1, "가짜 제목", "가짜 내용")]
    _sync(fake, store)

    assert query(data_dir, "SELECT id, name FROM courses ORDER BY id") == [
        (1, "가짜과목A"), (2, "가짜과목B")]
    assert _row(data_dir, 11, "course_id, name, due_at, url, submitted, submitted_at") == (
        1, "가짜 보고서", "2026-12-10T23:59:00+09:00",
        "https://canvas.example.com/courses/1/assignments/11", 1,
        "2026-12-02T00:00:00+09:00")
    assert query(data_dir, "SELECT id, course_id, title, message, posted_at "
                           "FROM announcements") == [
        (31, 1, "가짜 제목", "가짜 내용", "2026-12-02T00:30:00+09:00")]
    synced = [v for (v,) in query(data_dir, "SELECT value FROM lms_state")]
    assert "2026-12-02T10:00:00+09:00" in synced


def test_date_only_and_missing_due(data_dir, store):
    """12-B, 12-C"""
    fake = FakeCanvas()
    fake.assignments[1] = [assignment(11, due_at="2026-12-10"), assignment(12, due_at=None)]
    _sync(fake, store)

    assert _row(data_dir, 11, "due_at") == ("2026-12-10T23:59:00+09:00",)
    assert _row(data_dir, 12, "due_at") == (None,)


def test_submitted_and_online_flags(data_dir, store):
    """13-C, 13-D, 13-E"""
    fake = FakeCanvas()
    fake.assignments[1] = [
        assignment(11, state="graded", graded_at="2026-12-01T00:00:00Z"),
        assignment(12, state="unsubmitted", submitted_at="2026-12-01T00:00:00Z"),
        assignment(13, types=("on_paper",)),
        assignment(14, types=("none",)),
        assignment(15, types=("on_paper", "online_upload")),
        assignment(16, excused=True),
        assignment(17, state="pending_review", submitted_at="2026-12-01T00:00:00Z"),
    ]
    _sync(fake, store)

    rows = query(data_dir, "SELECT id, submitted, online, excused FROM assignments "
                           "WHERE course_id = 1 ORDER BY id")
    assert rows == [(11, 1, 1, 0), (12, 0, 1, 0), (13, 0, 0, 0), (14, 0, 0, 0),
                    (15, 0, 1, 0), (16, 0, 1, 1), (17, 1, 1, 0)]
    assert _row(data_dir, 11, "submitted_at, graded_at") == (None, "2026-12-01T09:00:00+09:00")


def test_resync_updates_without_duplicates(data_dir, store):
    """10-F"""
    fake = FakeCanvas()
    _sync(fake, store)
    fake.assignments[1] = [assignment(11, due_at="2026-12-20T14:59:00Z", state="submitted",
                                      submitted_at="2026-12-02T00:00:00Z")]
    _sync(fake, store, T0 + timedelta(hours=1))

    assert _row(data_dir, 11, "due_at, submitted") == ("2026-12-20T23:59:00+09:00", 1)
    for table, count in (("courses", 2), ("assignments", 2), ("announcements", 1)):
        assert query(data_dir, f"SELECT COUNT(*) FROM {table}") == [(count,)], table


def test_failed_course_is_skipped_and_reported(data_dir, store):
    """10-G, 13-G: 첫 과목이 실패해도 다음 과목은 반영하고, 실패한 과목은 그대로 둔다."""
    fake = FakeCanvas()
    fake.announcements = [announcement(31, 1, "이전 공지")]
    assert list(_sync(fake, store)) == []
    assignments = "SELECT * FROM assignments WHERE course_id = 1"
    notices = "SELECT * FROM announcements WHERE course_id = 1"
    before = query(data_dir, assignments), query(data_dir, notices)

    fake.assignments = {1: [], 2: [assignment(21, "바뀐 과제")]}
    fake.announcements = []
    fake.failing = {1}
    failed = _sync(fake, store, T0 + timedelta(hours=1))

    assert list(failed) == ["가짜과목A"]
    assert all(before) and (query(data_dir, assignments), query(data_dir, notices)) == before
    assert _row(data_dir, 21, "name") == ("바뀐 과제",)


def test_dropped_course_becomes_inactive_and_back(data_dir, store):
    """10-H"""
    from deskmate.todos import list_todos, set_done

    def keys():
        return {i.key for i in list_todos(store, include_done=True)}

    active = "SELECT id, active FROM courses ORDER BY id"
    fake = FakeCanvas()
    both = fake.courses
    _sync(fake, store)
    assert query(data_dir, active) == [(1, 1), (2, 1)]
    set_done(store, "lms:21", True, T0)

    fake.courses = both[:1]
    assert list(_sync(fake, store, T0 + timedelta(hours=1))) == []
    assert query(data_dir, active) == [(1, 1), (2, 0)]
    assert _row(data_dir, 21, "gone") == (0,)
    assert keys() == {"lms:11"}

    fake.courses = both
    _sync(fake, store, T0 + timedelta(hours=2))
    assert query(data_dir, active) == [(1, 1), (2, 1)]
    assert keys() == {"lms:11", "lms:21"}
    assert _item(store, "lms:21").done is True


def test_failed_course_list_changes_nothing(data_dir, store):
    """10-H: 과목 목록을 못 받으면 어떤 과목도 active=0 이 되지 않는다."""
    from deskmate.canvas import CanvasError
    from lms_fakes import reply

    _sync(FakeCanvas(), store)
    before = query(data_dir, "SELECT * FROM courses ORDER BY id")

    with pytest.raises(CanvasError):
        _sync(lambda request: reply({}, status=500), store, T0 + timedelta(hours=1))

    assert before and query(data_dir, "SELECT * FROM courses ORDER BY id") == before


def test_sync_command_reports_failed_course(tmp_path, data_dir, monkeypatch, capsys):
    """10-G: 실제 config.toml, .env, 네트워크 대신 임시 파일과 가짜 transport."""
    from deskmate import __main__, canvas

    config = tmp_path / "config.toml"
    config.write_text(f'lms_url = "https://canvas.example.com"\n'
                      f"data_dir = '{data_dir}'\n", encoding="utf-8")
    env = tmp_path / ".env"
    env.write_text(f"CANVAS_TOKEN={TOKEN}\n", encoding="utf-8")
    fake = FakeCanvas()
    fake.failing = {1}
    monkeypatch.setattr(__main__, "CONFIG_PATH", config)
    monkeypatch.setattr(__main__, "ENV_PATH", env)
    monkeypatch.setattr(canvas, "default_transport", fake)

    code = __main__.main(["sync"])

    out = capsys.readouterr()
    text = out.out + out.err
    assert code != 0
    assert "가짜과목A" in text and "가짜과목B" not in text
    assert TOKEN not in text
    assert query(data_dir, "SELECT id FROM assignments") == [(21,)]


def test_failure_on_second_page_is_not_partial(data_dir, store):
    """10-F, 13-G: 목록을 끝까지 못 받으면 그 과목은 바꾸지 않는다."""
    from lms_fakes import BASE, reply

    fake = FakeCanvas()
    fake.assignments[1] = [assignment(11), assignment(12)]
    _sync(fake, store)
    before = query(data_dir, "SELECT * FROM assignments WHERE course_id = 1 ORDER BY id")

    def broken(request):
        if "page=2" in request.full_url.replace("per_page", ""):
            return reply({}, status=500)
        if "/courses/1/assignments" in request.full_url:
            link = f'<{BASE}/api/v1/courses/1/assignments?page=2>; rel="next"'
            return reply([assignment(11, "바뀐 이름")], headers={"Link": link})
        return fake(request)

    _sync(broken, store, T0 + timedelta(hours=1))

    assert query(data_dir,
                 "SELECT * FROM assignments WHERE course_id = 1 ORDER BY id") == before


def test_gone_and_back(data_dir, store):
    """13-G"""
    from deskmate.todos import list_todos, set_done

    fake = FakeCanvas()
    _sync(fake, store)
    set_done(store, "lms:11", True, T0)

    fake.assignments[1] = []
    _sync(fake, store, T0 + timedelta(hours=1))
    assert _row(data_dir, 11, "gone") == (1,)
    assert "lms:11" not in [i.key for i in list_todos(store, include_done=True)]

    fake.assignments[1] = [assignment(11)]
    _sync(fake, store, T0 + timedelta(hours=2))
    assert _row(data_dir, 11, "gone") == (0,)
    assert _item(store, "lms:11").done is True


def test_later_submission_overrides_manual_mark(store):
    """13-F: 해제한 뒤 더 늦게 제출하면 완료."""
    from deskmate.todos import set_done

    fake = FakeCanvas()
    _sync(fake, store)
    set_done(store, "lms:11", False, T0)

    fake.assignments[1] = [assignment(11, state="submitted",
                                      submitted_at="2026-12-02T02:00:00Z")]  # 11:00 KST
    _sync(fake, store, T0 + timedelta(hours=2))

    assert _item(store, "lms:11").done is True


def test_manual_mark_survives_sync_after_older_submission(store):
    """13-F: 제출이 더 먼저면 직접 표시한 값 유지."""
    from deskmate.todos import set_done

    fake = FakeCanvas()
    fake.assignments[1] = [assignment(11, state="submitted",
                                      submitted_at="2026-12-02T00:00:00Z")]  # 09:00 KST
    _sync(fake, store)
    set_done(store, "lms:11", False, T0)
    _sync(fake, store, T0 + timedelta(hours=1))

    item = _item(store, "lms:11")
    assert (item.done, item.submitted) == (False, True)


def test_sync_sends_only_get_and_never_stores_token(data_dir, store, capsys):
    """10-D, 11"""
    fake = FakeCanvas()
    _sync(fake, store)
    fake.failing = {2}
    _sync(fake, store, T0 + timedelta(hours=1))

    assert fake.requests
    assert all(r.get_method() == "GET" and r.data is None for r in fake.requests)
    out = capsys.readouterr()
    assert TOKEN not in out.out + out.err
    assert TOKEN.encode() not in db_bytes(data_dir)


def test_sync_command_without_settings_names_the_key(tmp_path):
    """10-C: 설정이 없으면 네트워크에 가기 전에 키 이름을 알린다."""
    project = copy_project(tmp_path)

    result = run_cli(project, "sync")
    assert result.returncode != 0
    assert "lms_url" in result.stdout + result.stderr
    assert "Traceback" not in result.stderr

    (project / "config.toml").write_text('lms_url = "https://canvas.example.com"\n',
                                         encoding="utf-8")
    result = run_cli(project, "sync")
    assert result.returncode != 0
    assert "CANVAS_TOKEN" in result.stdout + result.stderr
    assert "Traceback" not in result.stderr


PAST, FUTURE = "2025-12-20T14:59:00Z", "2027-06-20T14:59:00Z"


@pytest.mark.parametrize("dates, active", [
    ({}, 1),
    ({"end_at": None, "term": {"end_at": None}}, 1),
    ({"end_at": PAST}, 0),
    ({"term": {"end_at": PAST}}, 0),
    ({"end_at": FUTURE}, 1),
    ({"term": {"end_at": FUTURE}}, 1),
    # 과목 종료일이 있으면 학기 종료일보다 우선한다.
    ({"end_at": FUTURE, "term": {"end_at": PAST}}, 1),
    ({"end_at": PAST, "term": {"end_at": FUTURE}}, 0),
])
def test_ended_course_is_inactive(data_dir, store, dates, active):
    """10-J"""
    fake = FakeCanvas()
    fake.courses = [{"id": 1, "name": "가짜과목A", **dates}]
    assert list(_sync(fake, store)) == []

    assert query(data_dir, "SELECT id, active FROM courses") == [(1, active)]
    # 끝난 과목은 과제와 공지를 조회하지 않는다.
    assert len(fake.requests) == (3 if active else 1)


def test_course_ending_later_hides_saved_items(data_dir, store):
    """10-J: 저장해 둔 과목이 끝나면 지우지 않고 숨긴다."""
    from deskmate.todos import list_todos

    fake = FakeCanvas()
    fake.courses = [{"id": 1, "name": "가짜과목A", "end_at": "2026-12-02T02:00:00Z"}]  # 11:00 KST
    _sync(fake, store)
    assert [i.key for i in list_todos(store, include_done=True)] == ["lms:11"]

    _sync(fake, store, T0 + timedelta(hours=2))
    assert query(data_dir, "SELECT active FROM courses") == [(0,)]
    assert list_todos(store, include_done=True) == []
    assert _row(data_dir, 11, "gone") == (0,)


# 5단계 — 36
def test_refresh_one_course(data_dir, store):
    from deskmate.canvas import CanvasError
    from deskmate.lms_sync import refresh_course

    fake = FakeCanvas()
    _sync(fake, store)
    fake.assignments = {1: [assignment(11, state="submitted",
                                       submitted_at="2026-12-02T00:00:00Z")], 2: []}
    fake.requests.clear()
    refresh_course(client(fake), store, 1)

    assert _row(data_dir, 11, "submitted") == (1,)
    assert _row(data_dir, 21, "gone") == (0,)
    assert [r.get_method() for r in fake.requests] == ["GET"]
    assert query(data_dir, "SELECT COUNT(*) FROM announcements") == [(1,)]

    fake.failing = {1}
    with pytest.raises(CanvasError):
        refresh_course(client(fake), store, 1)
    assert _row(data_dir, 11, "submitted, gone") == (1, 0)
