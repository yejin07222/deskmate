"""SQLite 저장소. 기록은 data_dir 아래 DB 파일에만 남긴다."""
import contextlib
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from .models import KST, Activity, AudioSource, Event, Record

DB_NAME = "deskmate.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS records(
    ts TEXT PRIMARY KEY, app TEXT NOT NULL, title TEXT,
    presence TEXT NOT NULL, reason TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audio(
    ts TEXT NOT NULL, app TEXT NOT NULL, title TEXT, PRIMARY KEY(ts, app));
CREATE TABLE IF NOT EXISTS events(ts TEXT NOT NULL, kind TEXT NOT NULL, detail TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS idle_questions(
    start_ts TEXT PRIMARY KEY, end_ts TEXT NOT NULL, asked_ts TEXT NOT NULL, answer INTEGER);
CREATE TABLE IF NOT EXISTS activity(
    ts TEXT PRIMARY KEY, category TEXT, todo_key TEXT, rule INTEGER NOT NULL, file TEXT);
CREATE TABLE IF NOT EXISTS task_files(
    todo_key TEXT NOT NULL, name TEXT NOT NULL, linked_ts TEXT NOT NULL,
    PRIMARY KEY(todo_key, name));
CREATE TABLE IF NOT EXISTS courses(
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, active INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS assignments(
    id INTEGER PRIMARY KEY, course_id INTEGER NOT NULL, name TEXT NOT NULL, due_at TEXT,
    url TEXT NOT NULL, submitted INTEGER NOT NULL, excused INTEGER NOT NULL,
    submitted_at TEXT, graded_at TEXT, online INTEGER NOT NULL, gone INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS announcements(
    id INTEGER PRIMARY KEY, course_id INTEGER NOT NULL, title TEXT NOT NULL,
    message TEXT NOT NULL, posted_at TEXT);
CREATE TABLE IF NOT EXISTS tasks(
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, title TEXT NOT NULL,
    due_at TEXT, course TEXT);
CREATE TABLE IF NOT EXISTS todo_done(
    key TEXT PRIMARY KEY, done INTEGER NOT NULL, changed_ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lms_state(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
TABLES = ("records", "audio", "events", "state", "idle_questions", "activity", "task_files")
# 할 일과 LMS 내용. 기본 wipe 는 남기고 wipe --all 만 지운다.
TODO_TABLES = ("courses", "assignments", "announcements", "tasks", "todo_done", "lms_state")


def to_text(ts: datetime) -> str:
    """한국 시간, 초 단위 ISO 8601. 문자열 순서가 곧 시간 순서."""
    return ts.astimezone(KST).isoformat(timespec="seconds")


def from_text(text: str) -> datetime:
    return datetime.fromisoformat(text)


class Store:
    def __init__(self, connection):
        self._db = connection
        # 기록 루프, 질문 워커, 단축키 스레드가 연결 하나를 함께 쓴다.
        self._lock = threading.RLock()

    @classmethod
    def open(cls, data_dir) -> "Store":
        data_dir = Path(data_dir)
        data_dir.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(data_dir / DB_NAME, timeout=10, check_same_thread=False)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA secure_delete=ON")
        with db:
            db.executescript(SCHEMA)
        return cls(db)

    def close(self):
        with self._lock:
            self._db.close()

    @contextlib.contextmanager
    def locked(self):
        """여러 호출을 다른 스레드가 끼어들지 못하게 묶는다."""
        with self._lock:
            yield

    def add_activities(self, activities):
        with self._lock, self._db:
            self._db.executemany(
                "INSERT OR IGNORE INTO activity VALUES (?, ?, ?, ?, ?)",
                [(to_text(a.ts), a.category, a.todo_key, a.rule, a.file) for a in activities])

    def activity_between(self, start, end) -> list[Activity]:
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM activity WHERE ts BETWEEN ? AND ? ORDER BY ts",
                (to_text(start), to_text(end)))
            return [Activity(from_text(r[0]), *r[1:]) for r in rows]

    def confirm_activity(self, start, end, studied: bool):
        """"공부했나요?" 답으로 바뀐 기록의 분류도 바꾼다."""
        sql = ("UPDATE activity SET category = ?, todo_key = NULL, rule = ? "
               "WHERE ts BETWEEN ? AND ? "
               "AND ts IN (SELECT ts FROM records WHERE reason = 'user_confirmed')")
        if studied:
            sql += " AND category = 'away'"  # 이미 할 일로 분류된 틱은 둔다
        with self._lock, self._db:
            self._db.execute(sql, ("study" if studied else "away", 7 if studied else 2,
                                   to_text(start), to_text(end)))

    def link_file(self, todo_key, name, ts):
        with self._lock, self._db:
            self._db.execute("INSERT OR IGNORE INTO task_files VALUES (?, ?, ?)",
                             (todo_key, name, to_text(ts)))

    def task_files(self) -> dict[str, set[str]]:
        """{파일 이름: 연결된 할 일 key}"""
        links = {}
        for row in self._rows("SELECT name, todo_key FROM task_files"):
            links.setdefault(row["name"], set()).add(row["todo_key"])
        return links

    def insert_records(self, records) -> int:
        inserted = 0
        with self._lock, self._db:
            for r in records:
                ts = to_text(r.ts)
                cursor = self._db.execute(
                    "INSERT OR IGNORE INTO records VALUES (?, ?, ?, ?, ?)",
                    (ts, r.app, r.title, r.presence, r.reason))
                if cursor.rowcount != 1:
                    continue
                inserted += 1
                self._db.executemany(
                    "INSERT OR IGNORE INTO audio VALUES (?, ?, ?)",
                    [(ts, a.app, a.title) for a in r.audio])
        return inserted

    def _record(self, row) -> Record:
        audio = self._db.execute(
            "SELECT app, title FROM audio WHERE ts = ? ORDER BY app", (row[0],))
        return Record(from_text(row[0]), *row[1:], tuple(AudioSource(*a) for a in audio))

    def records_between(self, start, end) -> list[Record]:
        """start 와 end 를 모두 포함한다."""
        bounds = (to_text(start), to_text(end))
        with self._lock:
            audio = {}
            for ts, app, title in self._db.execute(
                    "SELECT ts, app, title FROM audio WHERE ts BETWEEN ? AND ? "
                    "ORDER BY ts, app", bounds):
                audio.setdefault(ts, []).append(AudioSource(app, title))
            rows = self._db.execute(
                "SELECT * FROM records WHERE ts BETWEEN ? AND ? ORDER BY ts", bounds)
            return [Record(from_text(r[0]), *r[1:], tuple(audio.get(r[0], ()))) for r in rows]

    def last_record(self) -> Record | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM records ORDER BY ts DESC LIMIT 1").fetchone()
            return self._record(row) if row else None

    def latest_presence(self):
        """최신 기록부터 (ts, presence, reason). 중간에 멈춰도 된다."""
        before = None
        while True:
            with self._lock:
                rows = self._db.execute(
                    "SELECT ts, presence, reason FROM records WHERE ? IS NULL OR ts < ? "
                    "ORDER BY ts DESC LIMIT 500", (before, before)).fetchall()
            if not rows:
                return
            for ts, presence, reason in rows:
                yield from_text(ts), presence, reason
            before = rows[-1][0]

    def update_span(self, start, end, presence, reason, only_reasons=None) -> int:
        sql = "UPDATE records SET presence = ?, reason = ? WHERE ts BETWEEN ? AND ?"
        args = [presence, reason, to_text(start), to_text(end)]
        if only_reasons is not None:
            only_reasons = tuple(only_reasons)
            sql += f" AND reason IN ({','.join('?' * len(only_reasons))})"
            args += only_reasons
        with self._lock, self._db:
            return self._db.execute(sql, args).rowcount

    def add_event(self, ts, kind, detail=""):
        with self._lock, self._db:
            self._db.execute("INSERT INTO events VALUES (?, ?, ?)", (to_text(ts), kind, detail))

    def events_between(self, start, end, kind=None) -> list[Event]:
        sql = "SELECT ts, kind, detail FROM events WHERE ts BETWEEN ? AND ?"
        args = [to_text(start), to_text(end)]
        if kind is not None:
            sql += " AND kind = ?"
            args.append(kind)
        with self._lock:
            rows = self._db.execute(sql + " ORDER BY ts", args)
            return [Event(from_text(ts), k, d) for ts, k, d in rows]

    def get_state(self, key, default=""):
        with self._lock:
            row = self._db.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def set_state(self, key, value):
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO state VALUES (?, ?)", (key, value))

    def was_asked(self, start_ts) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM idle_questions WHERE start_ts = ?",
                                    (to_text(start_ts),)).fetchone() is not None

    def add_idle_question(self, start, end, asked, answer):
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO idle_questions VALUES (?, ?, ?, ?)",
                (to_text(start), to_text(end), to_text(asked),
                 None if answer is None else int(answer)))

    def _rows(self, sql, args=()) -> list[dict]:
        with self._lock:
            cursor = self._db.execute(sql, args)
            names = [column[0] for column in cursor.description]
            return [dict(zip(names, row)) for row in cursor]

    def set_courses(self, courses):
        """courses: (id, name, active) 목록. 여기 없는 과목은 active=0."""
        with self._lock, self._db:
            self._db.execute("UPDATE courses SET active = 0")
            self._db.executemany("INSERT OR REPLACE INTO courses VALUES (?, ?, ?)", courses)

    def replace_course(self, course_id, assignments, announcements):
        """한 과목을 한 트랜잭션으로 교체한다. 없어진 과제는 지우지 않고 gone=1."""
        with self._lock, self._db:
            self._db.execute("UPDATE assignments SET gone = 1 WHERE course_id = ?", (course_id,))
            self._db.executemany(
                "INSERT OR REPLACE INTO assignments VALUES (:id, :course_id, :name, :due_at, "
                ":url, :submitted, :excused, :submitted_at, :graded_at, :online, 0)",
                [{**a, "course_id": course_id} for a in assignments])
            self._db.execute("DELETE FROM announcements WHERE course_id = ?", (course_id,))
            self._db.executemany(
                "INSERT OR REPLACE INTO announcements VALUES "
                "(:id, :course_id, :title, :message, :posted_at)",
                [{**a, "course_id": course_id} for a in announcements])

    def set_lms_state(self, key, value):
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO lms_state VALUES (?, ?)", (key, value))

    def visible_assignments(self) -> list[dict]:
        return self._rows(
            "SELECT a.*, c.name AS course FROM assignments a JOIN courses c ON c.id = a.course_id "
            "WHERE a.gone = 0 AND c.active = 1")

    def has_assignment(self, assignment_id) -> bool:
        return bool(self._rows("SELECT 1 FROM assignments WHERE id = ?", (assignment_id,)))

    def add_task(self, kind, title, due_at, course) -> int:
        with self._lock, self._db:
            return self._db.execute(
                "INSERT INTO tasks (kind, title, due_at, course) VALUES (?, ?, ?, ?)",
                (kind, title, due_at, course)).lastrowid

    def tasks(self) -> list[dict]:
        return self._rows("SELECT * FROM tasks")

    def has_task(self, task_id) -> bool:
        return bool(self._rows("SELECT 1 FROM tasks WHERE id = ?", (task_id,)))

    def update_task(self, task_id, changes):
        """changes 의 키는 코드가 정한 열 이름(title, due_at)이다."""
        with self._lock, self._db:
            for column, value in changes.items():
                self._db.execute(f"UPDATE tasks SET {column} = ? WHERE id = ?", (value, task_id))

    def delete_task(self, task_id):
        with self._lock, self._db:
            self._db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            self._db.execute("DELETE FROM todo_done WHERE key = ?", (f"my:{task_id}",))

    def set_done_mark(self, key, done, changed_ts):
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO todo_done VALUES (?, ?, ?)",
                             (key, int(done), changed_ts))

    def done_marks(self) -> dict[str, tuple[bool, str]]:
        return {r["key"]: (bool(r["done"]), r["changed_ts"])
                for r in self._rows("SELECT * FROM todo_done")}

    def wipe_all(self, include_todos=False) -> dict[str, int]:
        with self._lock:
            with self._db:
                # 일시정지 상태는 남긴다. 지웠다고 기록이 다시 시작되면 안 된다.
                keep = {"state": " WHERE NOT (key = 'paused' AND value = '1')"}
                counts = {t: self._db.execute(f"DELETE FROM {t}{keep.get(t, '')}").rowcount
                          for t in TABLES + (TODO_TABLES if include_todos else ())}
            # 지운 내용이 WAL 이나 빈 페이지에 남지 않게 한다.
            self._db.execute("VACUUM")
            busy = self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
            if busy:
                raise sqlite3.OperationalError(
                    "다른 프로세스가 DB를 쓰는 중이라 WAL을 비우지 못함. 다시 실행해 주세요.")
        return counts
