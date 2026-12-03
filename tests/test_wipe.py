"""요구사항 8 — 명령 하나로 전체 삭제.

실제 data/ 를 지우지 않도록 패키지를 임시 폴더에 복사해 거기서 명령을 실행한다.
(data_dir 은 프로젝트 루트 기준이므로 복사본은 임시 폴더의 data/ 를 쓴다.)
"""
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from conftest import ROOT, T0, db_bytes
from lms_fakes import (copy_project, insert, query, run_cli, seed_assignment,
                       seed_course)

TABLES = ("records", "audio", "events", "idle_questions")


def _python(project, *args):
    env = {**os.environ, "PYTHONPATH": str(project), "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, *args], cwd=project, env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=60)


def test_wipe_command_removes_everything(tmp_path):
    from deskmate.models import AudioSource, Record
    from deskmate.store import Store

    project = tmp_path / "project"
    shutil.copytree(ROOT / "deskmate", project / "deskmate",
                    ignore=shutil.ignore_patterns("__pycache__"))
    data_dir = project / "data"

    # 안전장치: 복사본이 임시 폴더 밖의 데이터를 가리키면 지우기 전에 중단
    check = _python(project, "-c",
                    "from deskmate.config import load_config; print(load_config(None).data_dir)")
    assert check.returncode == 0, check.stderr
    assert Path(check.stdout.strip()).resolve() == data_dir.resolve()

    window_secret, song_secret = "지울창제목-XYZZY", "지울곡제목-PLUGH"
    store = Store.open(data_dir)
    store.insert_records([Record(ts=T0, app="notepad.exe", title=window_secret,
                                 presence="active", reason="input",
                                 audio=(AudioSource("spotify.exe", song_secret),))])
    store.add_event(T0, "start")
    store.close()
    db = next(data_dir.glob("*.db"))
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("INSERT INTO idle_questions (start_ts, end_ts, asked_ts, answer) "
                    "VALUES (?, ?, ?, ?)", (T0.isoformat(),) * 3 + (1,))

    result = _python(project, "-m", "deskmate", "wipe", "--yes")
    assert result.returncode == 0, result.stderr

    raw = db_bytes(data_dir)
    assert window_secret.encode() not in raw
    assert song_secret.encode() not in raw
    with closing(sqlite3.connect(db)) as con:
        counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}
    assert counts == dict.fromkeys(TABLES, 0)


def _seed_todos(data_dir):
    """직접 넣은 일, 완료 표시, LMS 내용과 사용 기록 한 줄."""
    from deskmate.models import Record
    from deskmate.store import Store

    store = Store.open(data_dir)
    store.insert_records([Record(ts=T0, app="notepad.exe", title="x",
                                 presence="active", reason="input")])
    store.set_state("paused", "1")
    store.close()
    seed_course(data_dir, name="지울과목-AAA")
    seed_assignment(data_dir, 11, name="지울과제-BBB")
    insert(data_dir, "announcements", id=31, course_id=1, title="지울공지-CCC",
           message="지울본문-DDD", posted_at=T0.isoformat())
    insert(data_dir, "tasks", kind="task", title="지울할일-EEE", due_at=None, course=None)
    insert(data_dir, "todo_done", key="my:1", done=1, changed_ts=T0.isoformat())
    insert(data_dir, "lms_state", key="synced", value=T0.isoformat())


KEPT = ("courses", "assignments", "announcements", "tasks", "todo_done", "lms_state")
SECRETS = ("지울과목-AAA", "지울과제-BBB", "지울공지-CCC", "지울본문-DDD", "지울할일-EEE")


def _count(data_dir, table):
    return query(data_dir, f"SELECT COUNT(*) FROM {table}")[0][0]


def test_wipe_keeps_todos_and_lms(tmp_path):
    """W-A"""
    project = copy_project(tmp_path)
    data_dir = project / "data"
    _seed_todos(data_dir)

    result = run_cli(project, "wipe", "--yes")
    assert result.returncode == 0, result.stderr

    assert _count(data_dir, "records") == 0
    assert {t: _count(data_dir, t) for t in KEPT} == dict.fromkeys(KEPT, 1)


def test_wipe_all_removes_everything_but_pause(tmp_path):
    """W-B"""
    project = copy_project(tmp_path)
    data_dir = project / "data"
    _seed_todos(data_dir)

    result = run_cli(project, "wipe", "--all", "--yes")
    assert result.returncode == 0, result.stderr

    raw = db_bytes(data_dir)
    for secret in SECRETS:
        assert secret.encode() not in raw, secret
    tables = KEPT + TABLES
    assert {t: _count(data_dir, t) for t in tables} == dict.fromkeys(tables, 0)
    assert query(data_dir, "SELECT key, value FROM state") == [("paused", "1")]


# 3단계 — 20-D
STAGE3_TABLES = ("activity", "task_files", "window_spans", "files", "launches",
                 "launch_items", "resume_offers")


def test_wipe_removes_stage3_tables(tmp_path):
    """새 기록 테이블은 사용 기록이다: --all 없이도 지운다."""
    project = copy_project(tmp_path)
    data_dir = project / "data"
    _seed_todos(data_dir)
    for table in STAGE3_TABLES:
        columns = query(data_dir, f"PRAGMA table_info({table})")
        assert columns, f"테이블 없음: {table}"
        # 형식에 상관없이 들어가는 값. 자동 증가 id 는 정수를 받는다.
        insert(data_dir, table, **{f'"{c[1]}"': 1 if c[5] else "지울값-STAGE3" for c in columns})

    result = run_cli(project, "wipe", "--yes")
    assert result.returncode == 0, result.stderr

    assert {t: _count(data_dir, t) for t in STAGE3_TABLES} == dict.fromkeys(STAGE3_TABLES, 0)
    assert "지울값-STAGE3".encode() not in db_bytes(data_dir)


# 4단계 — W
def test_wipe_removes_web_tabs(tmp_path):
    project = copy_project(tmp_path)
    data_dir = project / "data"
    _seed_todos(data_dir)
    insert(data_dir, "web_tabs", todo_key="my:1", app="whale.exe", title="지울탭-STAGE4",
           kind="front", first_ts=T0.isoformat(), last_ts=T0.isoformat(), ticks=1,
           url="https://site.example.com/지울주소-STAGE4", tries=0)

    result = run_cli(project, "wipe", "--yes")
    assert result.returncode == 0, result.stderr

    assert _count(data_dir, "web_tabs") == 0
    raw = db_bytes(data_dir)
    assert "지울탭-STAGE4".encode() not in raw and "지울주소-STAGE4".encode() not in raw


# 5단계 — W, 49
STAGE5_TABLES = ("decisions", "suggestions", "routines")


@pytest.mark.parametrize("flags", [(), ("--all",)])
def test_wipe_stage5(tmp_path, flags):
    project = copy_project(tmp_path)
    data_dir = project / "data"
    _seed_todos(data_dir)
    for table in STAGE5_TABLES + ("settings",):
        columns = query(data_dir, f"PRAGMA table_info({table})")
        assert columns, f"테이블 없음: {table}"
        insert(data_dir, table, **{f'"{c[1]}"': 1 if c[5] else "지울값-STAGE5" for c in columns})

    result = run_cli(project, "wipe", *flags, "--yes")
    assert result.returncode == 0, result.stderr

    assert {t: _count(data_dir, t) for t in STAGE5_TABLES} == dict.fromkeys(STAGE5_TABLES, 0)
    assert _count(data_dir, "settings") == (0 if flags else 1)
    if flags:
        assert "지울값-STAGE5".encode() not in db_bytes(data_dir)


# 6단계 — W
STAGE6_TABLES = ("judgments", "companions", "llm_calls", "title_answers", "title_cache",
                 "reviews")


@pytest.mark.parametrize("flags", [(), ("--all",)])
def test_wipe_stage6(tmp_path, flags):
    project = copy_project(tmp_path)
    data_dir = project / "data"
    _seed_todos(data_dir)
    for table in STAGE6_TABLES:
        columns = query(data_dir, f"PRAGMA table_info({table})")
        assert columns, f"테이블 없음: {table}"
        insert(data_dir, table, **{f'"{c[1]}"': 1 if c[5] else "지울값-STAGE6" for c in columns})

    result = run_cli(project, "wipe", *flags, "--yes")
    assert result.returncode == 0, result.stderr

    assert {t: _count(data_dir, t) for t in STAGE6_TABLES} == dict.fromkeys(STAGE6_TABLES, 0)
    assert "지울값-STAGE6".encode() not in db_bytes(data_dir)
