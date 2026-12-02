"""2단계 테스트 도구. 가짜 응답, 가짜 토큰, 가짜 과목명만 쓴다.

transport 약속: transport(urllib.request.Request) -> (상태 코드, 응답 헤더 dict, 본문 bytes).
transport 는 리다이렉트를 따라가지 않고 3xx 를 그대로 돌려준다.
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from urllib.parse import parse_qs, urlsplit

from conftest import ROOT

BASE = "https://canvas.example.com"
TOKEN = "FAKE-TOKEN-0000-QWERTY"


def reply(data, status=200, headers=None):
    return status, headers or {}, json.dumps(data).encode()


def assignment(id, name="가짜 과제", due_at="2026-12-10T14:59:00Z", types=("online_upload",),
               state="unsubmitted", submitted_at=None, graded_at=None, excused=False):
    return {"id": id, "name": name, "due_at": due_at,
            "html_url": f"{BASE}/courses/1/assignments/{id}",
            "submission_types": list(types),
            "submission": {"workflow_state": state, "submitted_at": submitted_at,
                           "graded_at": graded_at, "excused": excused}}


def announcement(id, course_id, title="가짜 공지", message="가짜 본문",
                 posted_at="2026-12-01T15:30:00Z"):
    return {"id": id, "context_code": f"course_{course_id}", "title": title,
            "message": message, "posted_at": posted_at}


class FakeCanvas:
    """속성을 바꾸면 다음 요청에 반영된다. 받은 요청은 requests 에 남는다."""

    def __init__(self):
        self.courses = [{"id": 1, "name": "가짜과목A"}, {"id": 2, "name": "가짜과목B"}]
        self.assignments = {1: [assignment(11)], 2: [assignment(21)]}
        self.announcements = [announcement(31, 1)]
        self.failing = set()  # 과제 조회가 500 인 과목 id
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        parts = urlsplit(request.full_url)
        if parts.path == "/api/v1/courses":
            return reply(self.courses)
        if parts.path == "/api/v1/announcements":
            codes = parse_qs(parts.query).get("context_codes[]", [])
            return reply([a for a in self.announcements if a["context_code"] in codes])
        course_id = int(parts.path.split("/")[4])
        if course_id in self.failing:
            return reply({"errors": "boom"}, status=500)
        return reply(self.assignments.get(course_id, []))


def client(transport, base=BASE):
    from deskmate.canvas import CanvasClient

    return CanvasClient(base, TOKEN, transport=transport)


def query(data_dir, sql, args=()):
    with closing(sqlite3.connect(data_dir / "deskmate.db")) as con, con:
        return con.execute(sql, args).fetchall()


def insert(data_dir, table, **values):
    query(data_dir, f"INSERT INTO {table} ({', '.join(values)}) "
                    f"VALUES ({', '.join('?' * len(values))})", tuple(values.values()))


def seed_course(data_dir, id=1, name="가짜과목A", active=1):
    insert(data_dir, "courses", id=id, name=name, active=active)


def seed_assignment(data_dir, id, **values):
    row = {"course_id": 1, "name": f"가짜 과제 {id}", "due_at": "2026-12-10T23:59:00+09:00",
           "url": f"{BASE}/courses/1/assignments/{id}", "submitted": 0, "excused": 0,
           "submitted_at": None, "graded_at": None, "online": 1, "gone": 0}
    insert(data_dir, "assignments", id=id, **{**row, **values})


def copy_project(tmp_path):
    """실제 config.toml, .env, data/ 를 건드리지 않도록 패키지만 임시 폴더에 복사한다."""
    project = tmp_path / "project"
    shutil.copytree(ROOT / "deskmate", project / "deskmate",
                    ignore=shutil.ignore_patterns("__pycache__"))
    return project


def run_cli(project, *args):
    env = {**os.environ, "PYTHONPATH": str(project), "PYTHONUTF8": "1"}
    env.pop("CANVAS_TOKEN", None)
    return subprocess.run([sys.executable, "-m", "deskmate", *args], cwd=project, env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
