"""SQLite 저장소. 기록은 data_dir 아래 DB 파일에만 남긴다."""
import contextlib
import json
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path

from . import images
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
CREATE TABLE IF NOT EXISTS window_spans(
    id INTEGER PRIMARY KEY AUTOINCREMENT, app TEXT NOT NULL, exe_path TEXT, title TEXT,
    file_name TEXT, first_ts TEXT NOT NULL, last_ts TEXT NOT NULL, closed INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS files(name TEXT PRIMARY KEY, path TEXT NOT NULL, seen_ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS launches(
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, source TEXT NOT NULL,
    todo_key TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS launch_guessed(
    launch_id INTEGER NOT NULL, kind TEXT NOT NULL, item TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS launch_items(
    launch_id INTEGER NOT NULL, "set" TEXT NOT NULL, kind TEXT NOT NULL, item TEXT NOT NULL,
    result TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS env_removed(
    todo_key TEXT NOT NULL, kind TEXT NOT NULL, item TEXT NOT NULL, how TEXT NOT NULL,
    removed_ts TEXT NOT NULL, restored_ts TEXT);
CREATE TABLE IF NOT EXISTS todo_names(key TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS todo_hidden(key TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS todo_goals(key TEXT PRIMARY KEY, minutes INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS resume_offers(
    break_start TEXT NOT NULL, todo_key TEXT NOT NULL, asked_ts TEXT NOT NULL, accepted_ts TEXT);
CREATE TABLE IF NOT EXISTS web_tabs(
    id INTEGER PRIMARY KEY AUTOINCREMENT, todo_key TEXT NOT NULL, app TEXT NOT NULL,
    title TEXT NOT NULL, kind TEXT NOT NULL, first_ts TEXT NOT NULL, last_ts TEXT NOT NULL,
    ticks INTEGER NOT NULL, url TEXT, tries INTEGER NOT NULL);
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
CREATE TABLE IF NOT EXISTS decisions(
    ts TEXT NOT NULL, observed TEXT NOT NULL, action TEXT NOT NULL, reason TEXT NOT NULL,
    suggestion_id INTEGER);
CREATE TABLE IF NOT EXISTS suggestions(
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, kind TEXT NOT NULL,
    situation TEXT NOT NULL, target TEXT, action TEXT NOT NULL, level TEXT NOT NULL,
    message TEXT NOT NULL, delivery TEXT NOT NULL, reaction TEXT, reaction_ts TEXT, via TEXT,
    launch_id INTEGER);
CREATE TABLE IF NOT EXISTS routines(
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, value TEXT NOT NULL,
    unit TEXT NOT NULL, weekday INTEGER, minute INTEGER NOT NULL,
    duration_min INTEGER NOT NULL, days INTEGER NOT NULL, found_ts TEXT NOT NULL,
    answer INTEGER, answered_ts TEXT, active INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS routine_auto(routine_id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS day_plans(
    day TEXT PRIMARY KEY, version INTEGER NOT NULL, state TEXT NOT NULL, items TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS plan_versions(
    day TEXT NOT NULL, seq INTEGER NOT NULL, ts TEXT NOT NULL, source TEXT NOT NULL,
    items TEXT NOT NULL, PRIMARY KEY(day, seq));
CREATE TABLE IF NOT EXISTS suggestion_cancelled(suggestion_id INTEGER PRIMARY KEY, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS launch_cancelled(launch_id INTEGER PRIMARY KEY, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS similar_asks(
    todo_key TEXT PRIMARY KEY, source_key TEXT NOT NULL, asked_ts TEXT NOT NULL,
    items TEXT NOT NULL, answer INTEGER, answered_ts TEXT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS judgments(
    ts TEXT PRIMARY KEY, rules_category TEXT, rules_todo_key TEXT, rules_rule INTEGER NOT NULL,
    source TEXT NOT NULL, vague INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS companions(
    ts TEXT NOT NULL, app TEXT NOT NULL, reason TEXT NOT NULL, PRIMARY KEY(ts, app));
CREATE TABLE IF NOT EXISTS llm_calls(
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, purpose TEXT NOT NULL,
    model TEXT NOT NULL, sent TEXT NOT NULL, received TEXT, reason TEXT, outcome TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS title_answers(
    app TEXT NOT NULL, title TEXT NOT NULL, category TEXT, todo_key TEXT, ts TEXT NOT NULL,
    PRIMARY KEY(app, title));
CREATE TABLE IF NOT EXISTS title_cache(
    app TEXT NOT NULL, title TEXT NOT NULL, model TEXT NOT NULL, category TEXT NOT NULL,
    todo_key TEXT, ts TEXT NOT NULL, PRIMARY KEY(app, title, model));
CREATE TABLE IF NOT EXISTS reviews(
    ts TEXT NOT NULL, kind TEXT NOT NULL, target TEXT, rule_action TEXT NOT NULL,
    llm_send INTEGER, reason TEXT, message TEXT, suggestion_id INTEGER);
CREATE TABLE IF NOT EXISTS labels(
    ts TEXT PRIMARY KEY, stratum TEXT NOT NULL, weight REAL NOT NULL,
    category TEXT, todo_key TEXT, labeled_ts TEXT);
CREATE TABLE IF NOT EXISTS tune_labels(
    ts TEXT PRIMARY KEY, stratum TEXT NOT NULL, weight REAL NOT NULL,
    category TEXT, todo_key TEXT, labeled_ts TEXT);
CREATE TABLE IF NOT EXISTS eval_answers(
    ts TEXT NOT NULL, model TEXT NOT NULL, category TEXT, todo_key TEXT,
    PRIMARY KEY(ts, model));
"""
TABLES = ("records", "audio", "events", "state", "idle_questions", "activity", "task_files",
          "window_spans", "files",
          "launches", "launch_items", "resume_offers", "web_tabs",
          "decisions", "suggestions", "routines",
          "judgments", "companions", "llm_calls", "title_answers", "title_cache", "reviews",
          "labels", "tune_labels", "eval_answers", "env_removed", "similar_asks", "routine_auto", "day_plans", "plan_versions",
          "launch_cancelled", "suggestion_cancelled", "launch_guessed")
# 앞뒤나 LLM 으로 정한 틱은 작업 환경(20)에 쓰지 않는다.
_NOT_GUESSED = ("ts NOT IN (SELECT ts FROM judgments WHERE source IN ('llm', 'neighbor'))")
# 할 일과 LMS 내용. 기본 wipe 는 남기고 wipe --all 만 지운다.
TODO_TABLES = ("courses", "assignments", "announcements", "tasks", "todo_done", "todo_goals", "todo_names", "todo_hidden", "lms_state",
               "settings")


def to_text(ts: datetime) -> str:
    """한국 시간, 초 단위 ISO 8601. 문자열 순서가 곧 시간 순서."""
    return ts.astimezone(KST).isoformat(timespec="seconds")


def from_text(text: str) -> datetime:
    return datetime.fromisoformat(text)



def observed(**parts) -> str:
    """결정 기록의 observed 글자. 같은 값이면 같은 글자가 되게 한다."""
    return json.dumps(parts, ensure_ascii=False, sort_keys=True)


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
        store = cls(db)
        store.icons_dir = data_dir / "icons"
        return store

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

    def track_windows(self, windows, now, max_gap_sec):
        """windows: (Window, 파일 이름). 안 보이게 된 창은 closed=1.

        마지막으로 본 지 오래된 구간은 일시정지 등이므로 닫힘으로도 이어짐으로도 보지 않는다.
        """
        ts = to_text(now)
        recent = to_text(now - timedelta(seconds=max_gap_sec))
        with self._lock, self._db:
            open_spans = {
                (app, name): number for number, app, name in self._db.execute(
                    "SELECT id, app, file_name FROM window_spans "
                    "WHERE closed = 0 AND last_ts >= ?", (recent,))}
            seen = set()
            for window, name in windows:
                key = (window.app.lower(), name)
                if key in seen:
                    continue
                seen.add(key)
                if key in open_spans:
                    self._db.execute(
                        "UPDATE window_spans SET last_ts = ?, title = ?, exe_path = ? "
                        "WHERE id = ?", (ts, window.title, window.exe_path, open_spans[key]))
                else:
                    self._db.execute(
                        "INSERT INTO window_spans (app, exe_path, title, file_name, first_ts, "
                        "last_ts, closed) VALUES (?, ?, ?, ?, ?, ?, 0)",
                        (key[0], window.exe_path, window.title, name, ts, ts))
            self._db.executemany(
                "UPDATE window_spans SET closed = 1 WHERE id = ?",
                [(number,) for key, number in open_spans.items() if key not in seen])

    def spans_between(self, start, end) -> list[dict]:
        """start~end 에 한 번이라도 열려 있던 창 구간."""
        return self._rows(
            "SELECT * FROM window_spans WHERE first_ts <= ? AND last_ts >= ? ORDER BY first_ts, id",
            (to_text(end), to_text(start)))

    def save_file(self, name, path, now):
        with self._lock, self._db:
            row = self._db.execute("SELECT path FROM files WHERE name = ?", (name,)).fetchone()
            if row is None or row[0] != path:
                self._db.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?)",
                                 (name, path, to_text(now)))

    def file_paths(self) -> dict[str, str]:
        return {r["name"]: r["path"] for r in self._rows("SELECT name, path FROM files")}

    def exe_path(self, app) -> str | None:
        rows = self._rows(
            "SELECT exe_path FROM window_spans WHERE app = ? AND exe_path IS NOT NULL "
            "AND exe_path != '' ORDER BY last_ts DESC LIMIT 1", (app.lower(),))
        return rows[0]["exe_path"] if rows else None

    def task_file_names(self, key) -> list[str]:
        """연결된 파일과, 그 과제로 분류된 틱에 맨 앞에 온 파일."""
        return [r["name"] for r in self._rows(
            f"SELECT name FROM task_files WHERE todo_key = ? UNION "
            "SELECT file FROM activity WHERE todo_key = ? AND file IS NOT NULL "
            f"AND {_NOT_GUESSED} ORDER BY 1",
            (key, key))]

    def task_sound_ticks(self, key) -> tuple[int, dict[str, int]]:
        """(그 과제 틱 수, {프로그램: 그중 소리 낸 틱 수})."""
        total = self._rows(f"SELECT COUNT(*) AS n FROM activity WHERE todo_key = ? AND {_NOT_GUESSED}",
                           (key,))[0]["n"]
        rows = self._rows(
            "SELECT au.app AS app, COUNT(*) AS n FROM audio au "
            "JOIN activity ac ON ac.ts = au.ts WHERE ac.todo_key = ? "
            f"AND ac.{_NOT_GUESSED} GROUP BY au.app", (key,))
        return total, {r["app"].lower(): r["n"] for r in rows}

    def task_ticks(self, key, until) -> list[str]:
        return [r["ts"] for r in self._rows(
            "SELECT ts FROM activity WHERE todo_key = ? AND ts <= ? ORDER BY ts",
            (key, to_text(until)))]

    def task_front_ticks(self, key, until) -> list[dict]:
        """그 과제로 분류된 틱의 (시각, 맨 앞 프로그램, 파일). 추측한 틱은 뺀다."""
        return self._rows(
            "SELECT ac.ts AS ts, r.app AS app, ac.file AS file FROM activity ac "
            "LEFT JOIN records r ON r.ts = ac.ts WHERE ac.todo_key = ? AND ac.ts <= ? "
            f"AND ac.{_NOT_GUESSED} ORDER BY ac.ts", (key, to_text(until)))

    def task_tick_counts(self, today, monday) -> list[tuple]:
        """[(할 일 key, 오늘 틱 수, 이번 주 틱 수, 전체 틱 수)]."""
        with self._lock:
            return self._db.execute(
                "SELECT todo_key, SUM(ts >= ?), SUM(ts >= ?), COUNT(*) FROM activity "
                "WHERE category = 'task' AND todo_key IS NOT NULL GROUP BY todo_key",
                (to_text(today), to_text(monday))).fetchall()

    def study_ticks(self, today, monday) -> tuple[int, int]:
        """(오늘, 이번 주) 할 일이나 공부로 분류된 틱 수."""
        with self._lock:
            row = self._db.execute(
                "SELECT SUM(ts >= ?), COUNT(*) FROM activity "
                "WHERE category IN ('task', 'study') AND ts >= ?",
                (to_text(today), to_text(monday))).fetchone()
        return row[0] or 0, row[1]

    def assignment_url(self, key) -> str | None:
        source, _, number = key.partition(":")
        if source != "lms":
            return None
        rows = self._rows("SELECT url FROM assignments WHERE id = ?", (int(number),))
        return rows[0]["url"] if rows else None

    def see_web_tab(self, todo_key, app, title, kind, now, max_gap_sec):
        """끊김 없이 이어지면 한 행을 늘린다."""
        ts = to_text(now)
        recent = to_text(now - timedelta(seconds=max_gap_sec))
        with self._lock, self._db:
            cursor = self._db.execute(
                "UPDATE web_tabs SET last_ts = ?, ticks = ticks + 1 WHERE todo_key = ? "
                "AND app = ? AND title = ? AND kind = ? AND last_ts >= ? AND last_ts < ?",
                (ts, todo_key, app, title, kind, recent, ts))
            if not cursor.rowcount:
                self._db.execute(
                    "INSERT INTO web_tabs (todo_key, app, title, kind, first_ts, last_ts, "
                    "ticks, url, tries) VALUES (?, ?, ?, ?, ?, ?, 1, NULL, 0)",
                    (todo_key, app, title, kind, ts, ts))

    def web_tabs(self, todo_key=None) -> list[dict]:
        return self._rows("SELECT * FROM web_tabs WHERE ? IS NULL OR todo_key = ? ORDER BY id",
                          (todo_key, todo_key))

    def unresolved_web_tabs(self, max_tries) -> list[dict]:
        return self._rows(
            "SELECT * FROM web_tabs WHERE url IS NULL AND tries < ? ORDER BY id", (max_tries,))

    def set_web_tab_url(self, number, url):
        """url 이 None 이면 못 찾은 횟수만 센다."""
        with self._lock, self._db:
            self._db.execute(
                "UPDATE web_tabs SET url = ?, tries = tries + 1 WHERE id = ?", (url, number))

    def delete_web_tab(self, number):
        with self._lock, self._db:
            self._db.execute("DELETE FROM web_tabs WHERE id = ?", (number,))

    def add_resume_offer(self, break_start, todo_key, asked):
        with self._lock, self._db:
            self._db.execute("INSERT INTO resume_offers VALUES (?, ?, ?, NULL)",
                             (to_text(break_start), todo_key, to_text(asked)))

    def latest_resume_offer(self) -> dict | None:
        """가장 최근 제안. 이미 수락했으면 None."""
        rows = self._rows("SELECT * FROM resume_offers ORDER BY asked_ts DESC LIMIT 1")
        return rows[0] if rows and rows[0]["accepted_ts"] is None else None

    def pending_resume(self, todo_key) -> datetime | None:
        """수락 전인 제안의 휴식 시작 시각."""
        rows = self._rows(
            "SELECT break_start FROM resume_offers WHERE todo_key = ? AND accepted_ts IS NULL "
            "ORDER BY asked_ts DESC LIMIT 1", (todo_key,))
        return from_text(rows[0]["break_start"]) if rows else None

    def accept_resume(self, todo_key, now):
        with self._lock, self._db:
            self._db.execute("UPDATE resume_offers SET accepted_ts = ? "
                             "WHERE todo_key = ? AND accepted_ts IS NULL",
                             (to_text(now), todo_key))

    def similar_ask(self, todo_key) -> dict | None:
        rows = self._rows("SELECT * FROM similar_asks WHERE todo_key = ?", (todo_key,))
        return rows[0] if rows else None

    def ask_similar(self, todo_key, source_key, items, now):
        """답하기 전에 다시 물으면 후보와 목록만 새로 한다."""
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO similar_asks VALUES (?, ?, ?, ?, NULL, NULL) "
                "ON CONFLICT(todo_key) DO UPDATE SET source_key = excluded.source_key, "
                "items = excluded.items", (todo_key, source_key, to_text(now), items))

    def answer_similar(self, todo_key, yes: bool, now):
        with self._lock, self._db:
            self._db.execute(
                "UPDATE similar_asks SET answer = ?, answered_ts = ? "
                "WHERE todo_key = ? AND answer IS NULL", (int(yes), to_text(now), todo_key))

    def env_removed(self, todo_key) -> list[dict]:
        """뺀 기록 (되돌린 것 포함), 오래된 것부터."""
        return self._rows("SELECT * FROM env_removed WHERE todo_key = ? ORDER BY rowid",
                          (todo_key,))

    def add_env_removed(self, todo_key, kind, item, how, now):
        with self._lock, self._db:
            self._db.execute("INSERT INTO env_removed VALUES (?, ?, ?, ?, ?, NULL)",
                             (todo_key, kind, item, how, to_text(now)))

    def restore_env(self, todo_key, kind, item, now) -> bool:
        """행은 지우지 않고 되돌린 시각을 남긴다."""
        with self._lock, self._db:
            return self._db.execute(
                "UPDATE env_removed SET restored_ts = ? WHERE todo_key = ? AND kind = ? "
                "AND item = ? AND restored_ts IS NULL",
                (to_text(now), todo_key, kind, item)).rowcount > 0

    def add_launch(self, now, source, todo_key, rows) -> int:
        """rows: (set, (종류, 값), 결과)."""
        with self._lock, self._db:
            number = self._db.execute(
                "INSERT INTO launches (ts, source, todo_key) VALUES (?, ?, ?)",
                (to_text(now), source, todo_key)).lastrowid
            self._db.executemany(
                "INSERT INTO launch_items VALUES (?, ?, ?, ?, ?)",
                [(number, group, kind, value, result)
                 for group, (kind, value), result in rows])
        return number

    def launches(self) -> list[dict]:
        """열기 기록. 취소한 시작은 없던 일이라 돌려주지 않는다."""
        return self._rows("SELECT * FROM launches WHERE id NOT IN "
                          "(SELECT launch_id FROM launch_cancelled) ORDER BY id")

    def cancel_start(self, todo_key, since, now):
        """since 이후의 시작을 없던 일로: 열기 기록을 빼고, 그 뒤의 분류와 학습을 지운다."""
        since_text = to_text(since)
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR IGNORE INTO launch_cancelled SELECT id, ? FROM launches "
                "WHERE todo_key = ? AND ts >= ? AND ts <= ?",
                (to_text(now), todo_key, since_text, to_text(now)))
            self._db.execute("UPDATE activity SET category = NULL, todo_key = NULL "
                             "WHERE todo_key = ? AND ts >= ?", (todo_key, since_text))
            self._db.execute("DELETE FROM web_tabs WHERE todo_key = ? AND first_ts >= ?",
                             (todo_key, since_text))
            self._db.execute("DELETE FROM task_files WHERE todo_key = ? AND linked_ts >= ?",
                             (todo_key, since_text))

    def launch_items(self, launch_id) -> list[dict]:
        return self._rows("SELECT * FROM launch_items WHERE launch_id = ?", (launch_id,))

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
            self._put_assignments(course_id, assignments)
            self._db.execute("DELETE FROM announcements WHERE course_id = ?", (course_id,))
            self._db.executemany(
                "INSERT OR REPLACE INTO announcements VALUES "
                "(:id, :course_id, :title, :message, :posted_at)",
                [{**a, "course_id": course_id} for a in announcements])

    def get_lms_state(self, key) -> str | None:
        rows = self._rows("SELECT value FROM lms_state WHERE key = ?", (key,))
        return rows[0]["value"] if rows else None

    def set_lms_state(self, key, value):
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO lms_state VALUES (?, ?)", (key, value))

    def visible_assignments(self) -> list[dict]:
        return self._rows(
            "SELECT a.*, c.name AS course FROM assignments a JOIN courses c ON c.id = a.course_id "
            "WHERE a.gone = 0 AND c.active = 1")

    def has_assignment(self, assignment_id) -> bool:
        return bool(self._rows("SELECT 1 FROM assignments WHERE id = ?", (assignment_id,)))

    def course_names(self) -> list[str]:
        """수강 중인 LMS 과목과 직접 넣은 일의 과목."""
        return [r["name"] for r in self._rows(
            "SELECT name FROM courses WHERE active = 1 UNION "
            "SELECT course FROM tasks WHERE course IS NOT NULL AND course != '' ORDER BY 1")]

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

    def usage_between(self, start, end) -> list[dict]:
        """기록과 분류를 틱별로 합친 것 (시간 순)."""
        return self._rows(
            "SELECT r.ts, r.app, r.title, r.presence, a.category, a.todo_key, a.file "
            "FROM records r LEFT JOIN activity a ON a.ts = r.ts "
            "WHERE r.ts BETWEEN ? AND ? ORDER BY r.ts", (to_text(start), to_text(end)))

    def routines(self) -> list[dict]:
        return self._rows("SELECT * FROM routines ORDER BY id")

    def add_routine(self, values):
        """values 의 키는 코드가 정한 열 이름이다."""
        with self._lock, self._db:
            self._db.execute(
                f"INSERT INTO routines ({', '.join(values)}) "
                f"VALUES ({', '.join('?' * len(values))})", tuple(values.values()))

    def update_routine(self, number, changes):
        with self._lock, self._db:
            for column, value in changes.items():
                self._db.execute(f"UPDATE routines SET {column} = ? WHERE id = ?",
                                 (value, number))

    def title_counts(self, table) -> list[tuple]:
        """table 은 코드가 정한 표 이름이다."""
        return [(r["title"], r["n"]) for r in self._rows(
            f"SELECT title, COUNT(*) AS n FROM {table} WHERE title IS NOT NULL GROUP BY title")]

    def replace_titles(self, changes):
        """changes: (표, 지금 제목, 새 제목). 지운 내용이 WAL 에 남지 않게 비운다."""
        with self._lock:
            with self._db:
                for table, old, new in changes:
                    self._db.execute(f"UPDATE {table} SET title = ? WHERE title = ?", (new, old))
            self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def day_plan(self, day) -> dict | None:
        rows = self._rows("SELECT * FROM day_plans WHERE day = ?", (day,))
        return {**rows[0], "items": json.loads(rows[0]["items"])} if rows else None

    def add_plan_version(self, day, source, items, now):
        """source: auto(DeskMate가 짠 것) | user(내가 확정한 것)."""
        with self._lock, self._db:
            seq = self._db.execute("SELECT COUNT(*) FROM plan_versions WHERE day = ?",
                                   (day,)).fetchone()[0]
            self._db.execute("INSERT INTO plan_versions VALUES (?, ?, ?, ?, ?)",
                             (day, seq, to_text(now), source,
                              json.dumps(items, ensure_ascii=False)))

    def plan_versions(self, day) -> list[dict]:
        return [{**r, "items": json.loads(r["items"])} for r in self._rows(
            "SELECT * FROM plan_versions WHERE day = ? ORDER BY seq", (day,))]

    def save_day_plan(self, day, version, state, items) -> dict:
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO day_plans VALUES (?, ?, ?, ?)",
                             (day, version, state, json.dumps(items, ensure_ascii=False)))
        return {"day": day, "version": version, "state": state, "items": items}

    def decision_reason(self, suggestion_id) -> str | None:
        rows = self._rows("SELECT reason FROM decisions WHERE suggestion_id = ? "
                          "ORDER BY rowid DESC LIMIT 1", (suggestion_id,))
        return rows[0]["reason"] if rows else None

    def find_decision(self, action, observed) -> str | None:
        """같은 관찰(observed 글자 그대로)로 남긴 가장 최근 결정의 이유."""
        rows = self._rows("SELECT reason FROM decisions WHERE action = ? AND observed = ? "
                          "ORDER BY rowid DESC LIMIT 1", (action, observed))
        return rows[0]["reason"] if rows else None

    def new_environment(self, since) -> tuple[int, int]:
        """since 부터 처음 연 (할 일, 종류, 항목)의 (할 일 수, 항목 수)."""
        rows = self._rows(
            "SELECT DISTINCT l.todo_key, li.kind, li.item FROM launches l "
            "JOIN launch_items li ON li.launch_id = l.id WHERE l.ts >= ? AND NOT EXISTS ("
            "SELECT 1 FROM launches l2 JOIN launch_items li2 ON li2.launch_id = l2.id "
            "WHERE l2.todo_key = l.todo_key AND li2.kind = li.kind AND li2.item = li.item "
            "AND l2.ts < ?)", (to_text(since), to_text(since)))
        return len({r["todo_key"] for r in rows}), len(rows)

    def similar_answered_since(self, since) -> int:
        return len(self._rows("SELECT 1 FROM similar_asks WHERE answer = 1 AND answered_ts >= ?",
                              (to_text(since),)))

    def routine_auto(self) -> set[int]:
        """"자동으로 켜기"를 고른 반복 일."""
        return {r["routine_id"] for r in self._rows("SELECT routine_id FROM routine_auto")}

    def set_routine_auto(self, number, on: bool):
        sql = ("INSERT OR IGNORE INTO routine_auto VALUES (?)" if on
               else "DELETE FROM routine_auto WHERE routine_id = ?")
        with self._lock, self._db:
            self._db.execute(sql, (number,))

    def todo_names(self) -> dict[str, str]:
        """LMS 과제의 바꾼 이름. 동기화가 건드리지 않는 곳에 둔다."""
        return {r["key"]: r["name"] for r in self._rows("SELECT * FROM todo_names")}

    def set_todo_name(self, key, name):
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO todo_names VALUES (?, ?)", (key, name))

    def hidden_todos(self) -> set[str]:
        return {r["key"] for r in self._rows("SELECT key FROM todo_hidden")}

    def hide_todo(self, key):
        with self._lock, self._db:
            self._db.execute("INSERT OR IGNORE INTO todo_hidden VALUES (?)", (key,))

    def goals(self) -> dict[str, int]:
        """{할 일 key: 목표 분}"""
        return {r["key"]: r["minutes"] for r in self._rows("SELECT * FROM todo_goals")}

    def set_goal(self, key, minutes):
        """minutes 가 None 이면 지운다."""
        with self._lock, self._db:
            self._db.execute("DELETE FROM todo_goals WHERE key = ?", (key,))
            if minutes is not None:
                self._db.execute("INSERT INTO todo_goals VALUES (?, ?)", (key, minutes))

    def get_setting(self, key, default=""):
        rows = self._rows("SELECT value FROM settings WHERE key = ?", (key,))
        return rows[0]["value"] if rows else default

    def set_setting(self, key, value):
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, value))

    def add_decision(self, ts, observed, action, reason, suggestion_id):
        with self._lock, self._db:
            self._db.execute("INSERT INTO decisions VALUES (?, ?, ?, ?, ?)",
                             (to_text(ts), observed, action, reason, suggestion_id))

    def suggestions(self, unanswered=False) -> list[dict]:
        """cancelled: 수락한 뒤 5분 안에 시작을 취소한 제안이면 1."""
        return self._rows(
            "SELECT s.*, s.id IN (SELECT suggestion_id FROM suggestion_cancelled) AS cancelled "
            "FROM suggestions s WHERE ? = 0 OR reaction IS NULL ORDER BY ts, id",
            (int(unanswered),))

    def mark_suggestion_cancelled(self, number, now):
        with self._lock, self._db:
            self._db.execute("INSERT OR IGNORE INTO suggestion_cancelled VALUES (?, ?)",
                             (number, to_text(now)))

    def add_suggestion(self, **values) -> int:
        """values 의 키는 코드가 정한 열 이름이다."""
        with self._lock, self._db:
            return self._db.execute(
                f"INSERT INTO suggestions ({', '.join(values)}) "
                f"VALUES ({', '.join('?' * len(values))})", tuple(values.values())).lastrowid

    def react(self, number, reaction, now, via) -> bool:
        """아직 답이 없을 때만 남긴다."""
        with self._lock, self._db:
            return self._db.execute(
                "UPDATE suggestions SET reaction = ?, reaction_ts = ?, via = ? "
                "WHERE id = ? AND reaction IS NULL",
                (reaction, to_text(now), via, number)).rowcount == 1

    def set_delivery(self, number, delivery):
        with self._lock, self._db:
            self._db.execute("UPDATE suggestions SET delivery = ? WHERE id = ?",
                             (delivery, number))

    def set_suggestion_launch(self, number, launch_id):
        with self._lock, self._db:
            self._db.execute("UPDATE suggestions SET launch_id = ? WHERE id = ?",
                             (launch_id, number))

    def set_category(self, start, end, category):
        with self._lock, self._db:
            self._db.execute(
                "UPDATE activity SET category = ?, todo_key = NULL WHERE ts BETWEEN ? AND ?",
                (category, to_text(start), to_text(end)))

    def replace_assignments(self, course_id, assignments):
        """없어진 과제는 지우지 않고 gone=1. 공지는 그대로 둔다."""
        with self._lock, self._db:
            self._put_assignments(course_id, assignments)

    def _put_assignments(self, course_id, assignments):
        self._db.execute("UPDATE assignments SET gone = 1 WHERE course_id = ?", (course_id,))
        self._db.executemany(
            "INSERT OR REPLACE INTO assignments VALUES (:id, :course_id, :name, :due_at, "
            ":url, :submitted, :excused, :submitted_at, :graded_at, :online, 0)",
            [{**a, "course_id": course_id} for a in assignments])

    def wipe_all(self, include_todos=False) -> dict[str, int]:
        with self._lock:
            with self._db:
                # 일시정지 상태는 남긴다. 지웠다고 기록이 다시 시작되면 안 된다.
                keep = {"state": " WHERE NOT (key = 'paused' AND value = '1')"}
                counts = {t: self._db.execute(f"DELETE FROM {t}{keep.get(t, '')}").rowcount
                          for t in TABLES + (TODO_TABLES if include_todos else ())}
            if include_todos:
                images.remove_all_todos(self.icons_dir)
            # 지운 내용이 WAL 이나 빈 페이지에 남지 않게 한다.
            self._db.execute("VACUUM")
            busy = self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
            if busy:
                raise sqlite3.OperationalError(
                    "다른 프로세스가 DB를 쓰는 중이라 WAL을 비우지 못함. 다시 실행해 주세요.")
        return counts

    def llm_call_count(self, day: str) -> int:
        return self._rows("SELECT COUNT(*) AS n FROM llm_calls WHERE substr(ts, 1, 10) = ? "
                          "AND purpose != 'eval'", (day,))[0]["n"]

    def add_guessed(self, launch_id, items):
        """추정으로 연 항목. 나중에 따로 센다."""
        with self._lock, self._db:
            self._db.executemany("INSERT INTO launch_guessed VALUES (?, ?, ?)",
                                 [(launch_id, kind, item) for kind, item in items])

    def guessed(self, launch_id) -> set:
        return {(r["kind"], r["item"]) for r in self._rows(
            "SELECT kind, item FROM launch_guessed WHERE launch_id = ?", (launch_id,))}

    def add_llm_call(self, ts, purpose, model, sent) -> int:
        with self._lock, self._db:
            return self._db.execute(
                "INSERT INTO llm_calls (ts, purpose, model, sent, outcome) "
                "VALUES (?, ?, ?, ?, 'pending')", (ts, purpose, model, sent)).lastrowid

    def finish_llm_call(self, number, received, reason, outcome):
        with self._lock, self._db:
            self._db.execute(
                "UPDATE llm_calls SET received = ?, reason = ?, outcome = ? WHERE id = ?",
                (received, reason, outcome, number))

    def llm_calls(self, limit=50) -> list[dict]:
        """최근 것부터."""
        return self._rows("SELECT * FROM llm_calls ORDER BY id DESC LIMIT ?", (limit,))

    def add_judgments(self, rows):
        """rows: (ts, 규칙 분류, 규칙 할 일, 규칙 번호, 애매한지)."""
        with self._lock, self._db:
            self._db.executemany(
                "INSERT OR IGNORE INTO judgments VALUES (?, ?, ?, ?, 'rules', ?)",
                [(to_text(ts), category, key, rule, int(vague))
                 for ts, category, key, rule, vague in rows])

    def judged_between(self, start, end) -> list[dict]:
        """틱별 기록, 최종 분류, 판단 출처 (시간 순)."""
        return self._rows(
            "SELECT r.ts, r.app, r.title, r.presence, a.category, a.todo_key, j.source, j.vague "
            "FROM judgments j JOIN records r ON r.ts = j.ts JOIN activity a ON a.ts = j.ts "
            "WHERE j.ts BETWEEN ? AND ? ORDER BY j.ts", (to_text(start), to_text(end)))

    def set_judged(self, times, category, todo_key, source):
        """times 는 to_text 문자열. 규칙만의 결과(judgments.rules_*)는 바꾸지 않는다."""
        with self._lock, self._db:
            self._db.executemany(
                "UPDATE activity SET category = ?, todo_key = ? WHERE ts = ?",
                [(category, todo_key, ts) for ts in times])
            self._db.executemany(
                "UPDATE judgments SET source = ? WHERE ts = ?", [(source, ts) for ts in times])

    def title_answer(self, app, title) -> dict | None:
        rows = self._rows("SELECT * FROM title_answers WHERE app = ? AND title = ?", (app, title))
        return rows[0] if rows else None

    def title_answers(self) -> list[dict]:
        """최근 것부터."""
        return self._rows("SELECT * FROM title_answers ORDER BY ts DESC")

    def save_title_answer(self, app, title, category, todo_key, ts):
        """category 가 None 이면 "추측이 아니다": 규칙 결과를 두고 다시 묻지 않는다."""
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO title_answers VALUES (?, ?, ?, ?, ?)",
                             (app, title, category, todo_key, to_text(ts)))

    def cached_title(self, app, title, model) -> dict | None:
        rows = self._rows("SELECT * FROM title_cache WHERE app = ? AND title = ? AND model = ?",
                          (app, title, model))
        return rows[0] if rows else None

    def cache_title(self, app, title, model, category, todo_key, ts):
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO title_cache VALUES (?, ?, ?, ?, ?, ?)",
                             (app, title, model, category, todo_key, to_text(ts)))

    def add_companions(self, ts, marks):
        """marks: (프로그램, 이유 "sound"|"switch")."""
        with self._lock, self._db:
            self._db.executemany("INSERT OR IGNORE INTO companions VALUES (?, ?, ?)",
                                 [(to_text(ts), app, reason) for app, reason in marks])

    def add_review(self, ts, kind, target, rule_action, llm_send, reason, message,
                   suggestion_id=None):
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO reviews VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (to_text(ts), kind, target, rule_action,
                 None if llm_send is None else int(llm_send), reason, message, suggestion_id))

    def reviews(self) -> list[dict]:
        """시간 순."""
        return self._rows("SELECT * FROM reviews ORDER BY ts, rowid")

    def decisions(self, limit=50) -> list[dict]:
        """최근 것부터."""
        return self._rows("SELECT * FROM decisions ORDER BY rowid DESC LIMIT ?", (limit,))

    def last_llm_error(self) -> str | None:
        rows = self._rows("SELECT outcome FROM llm_calls WHERE outcome NOT IN ('ok', 'pending') "
                          "ORDER BY id DESC LIMIT 1")
        return rows[0]["outcome"] if rows else None

    def web_tab_links(self) -> list[tuple]:
        """주소를 찾은 탭의 (제목, 주소). 같은 쌍은 한 번."""
        return [(r["title"], r["url"]) for r in self._rows(
            "SELECT DISTINCT title, url FROM web_tabs WHERE url IS NOT NULL AND title IS NOT NULL")]

    def judged_all(self) -> list[dict]:
        return self._rows(
            "SELECT r.ts, r.app, r.title, r.presence, r.reason, a.category, a.todo_key, a.file, "
            "j.rules_category, j.rules_todo_key, j.rules_rule, j.vague, j.source "
            "FROM judgments j JOIN records r ON r.ts = j.ts JOIN activity a ON a.ts = j.ts "
            "ORDER BY j.ts")

    def labels(self) -> list[dict]:
        """뽑은 순서."""
        return self._rows("SELECT ts, stratum, weight, category, todo_key, labeled_ts FROM labels "
                          "ORDER BY rowid")

    def tune_labels(self) -> list[dict]:
        """고치기용으로 보관한 정답."""
        return self._rows("SELECT ts, stratum, weight, category, todo_key, labeled_ts "
                          "FROM tune_labels ORDER BY rowid")

    def keep_labels(self):
        """지금 표본을 고치기용으로 옮긴다. 이미 보관한 것이 있으면 둔다."""
        with self._lock, self._db:
            if not self._db.execute("SELECT 1 FROM tune_labels").fetchone():
                self._db.execute("INSERT INTO tune_labels SELECT ts, stratum, weight, category, "
                                 "todo_key, labeled_ts FROM labels ORDER BY rowid")

    def clear_labels(self):
        with self._lock, self._db:
            self._db.execute("DELETE FROM labels")

    def add_labels(self, rows):
        """rows: (ts, 칸, 가중치)."""
        with self._lock, self._db:
            self._db.executemany(
                "INSERT OR IGNORE INTO labels (ts, stratum, weight) VALUES (?, ?, ?)", rows)

    def set_label(self, ts, category, todo_key, labeled_ts):
        with self._lock, self._db:
            self._db.execute(
                "UPDATE labels SET category = ?, todo_key = ?, labeled_ts = ? WHERE ts = ?",
                (category, todo_key, labeled_ts, ts))

    def eval_answers(self) -> list[dict]:
        return self._rows("SELECT * FROM eval_answers")

    def add_eval_answer(self, ts, model, category, todo_key):
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO eval_answers VALUES (?, ?, ?, ?)",
                             (ts, model, category, todo_key))
