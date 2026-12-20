"""데모 모드 (요구사항 40). 가짜 3주치 기록과 과제로 DeskMate 전체를 돌린다.

임시 폴더만 쓰고 config.toml, .env, data/ 를 읽지 않는다. 창 관찰, 열기, 알림, LMS 는 가짜다.
"""
import dataclasses
import html
import json
import random
import tempfile
import threading
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs

from . import coach, decide, evaluate, lms_sync, routine, session, web
from .config import PROJECT_ROOT, load_config
from .judge import Judge
from .llm import LLM
from .models import KST, AudioSource, Record, Sample, Window
from .recorder import Recorder
from .store import Store, to_text

PORT = 8766
LMS_URL = "https://lms.demo.invalid"
MAX_RUN_MIN = 120
HOST_HEADERS = ("127.0.0.1", "localhost")
SCENES = {"task": "과제", "video": "영상", "lecture": "강의", "away": "자리 비움",
          "idle": "바탕 화면"}
_TENDENCY = {decide.LESS: "덜", decide.BASE: "기본", decide.MORE: "더"}
_KINDS = {"next": "할 일 제안", "rest": "긴 휴식", "risk": "마감 위험", "resume": "이어하기"}
REPORT = "가짜 실험 보고서"
COURSES = ((1, "가짜물리"), (2, "가짜글쓰기"))
# (번호, 과목, 이름, 오늘부터 마감까지 일수)
ASSIGNMENTS = ((101, 1, REPORT, 9), (102, 2, "가짜 독후감 초안", 12), (103, 1, "가짜 문제풀이 묶음", 16))
# (시, 길이 분, 장면, 평일만)
# 정답 표본 200개를 뽑을 수 있을 만큼 길게 둔다.
DAY = ((9, 25, "vocab", False), (13, 25, "news", True), (16, 22, "diary", False),
       (19, 50, "task", False), (21, 40, "video", False))


class DemoClock:
    def __init__(self, now):
        self.current = now

    def now(self):
        return self.current

    def advance(self, seconds):
        self.current += timedelta(seconds=seconds)


class _Desk:
    """장면마다 맨 앞 창, 소리, 열린 창."""

    def __init__(self, folder):
        apps, files = folder / "apps", folder / "files"
        for place, names in ((apps, ("winword.exe", "spotify.exe", "whale.exe", "vocab.exe",
                                     "diary.exe", "acrord32.exe")),
                             (files, (f"{REPORT}.docx", "가짜 강의 3주차.pdf"))):
            place.mkdir(parents=True, exist_ok=True)
            for name in names:
                (place / name).write_bytes(b"")
        self.paths = {p.name: str(p) for p in (*apps.iterdir(), *files.iterdir())}

        def window(app, title):
            return Window(app, self.paths.get(app, ""), title)

        report = window("winword.exe", f"{REPORT}.docx - Word")
        music = window("spotify.exe", "Spotify")
        sound = (AudioSource("spotify.exe", "가짜 노래"),)
        self.scenes = {
            "task": (report, (music,), sound),
            "lecture": (window("acrord32.exe", "가짜 강의 3주차.pdf - Reader"), (), ()),
            "video": (window("whale.exe", "가짜 예능 모음 - 가짜TV - Whale"), (), ()),
            "news": (window("whale.exe", "오늘의 소식 - 가짜뉴스 - Whale"), (), ()),
            "vocab": (window("vocab.exe", "가짜 단어장"), (), ()),
            "diary": (window("diary.exe", "가짜 일기장"), (), ()),
            "idle": (window("explorer.exe", ""), (), ()),
            "away": (window("explorer.exe", ""), (), ()),
        }


class DemoProbe:
    def __init__(self, clock, desk):
        self.clock, self.desk = clock, desk
        self.scene = "idle"

    @property
    def windows(self):
        front, back, _ = self.desk.scenes[self.scene]
        return (front, *back)

    def sample(self):
        front, _, audio = self.desk.scenes[self.scene]
        away = self.scene == "away"
        return Sample(ts=self.clock.now(), app=front.app, title=front.title,
                      idle_seconds=0.0, locked=away, audio=audio, windows=self.windows)


class _Recorder(Recorder):
    """워커 스레드 없이 그 자리에서 돈다. 화면에 바로 보이게."""

    def _background(self, error_kind, work, *args):
        try:
            work(*args)
        except Exception as e:
            self._log(error_kind, type(e).__name__)
        return threading.Thread()  # 시작하지 않았으므로 살아 있지 않다


class _LMS:
    def __init__(self, now):
        self.rows = {}
        for number, course, name, days in ASSIGNMENTS:
            due = (now + timedelta(days=days)).replace(hour=23, minute=59, second=0)
            self.rows.setdefault(course, []).append({
                "id": number, "name": name, "due_at": due.isoformat(),
                "html_url": f"{LMS_URL}/courses/{course}/assignments/{number}",
                "submission": {"workflow_state": "unsubmitted"},
                "submission_types": ["online_upload"]})

    def courses(self):
        return [{"id": number, "name": name} for number, name in COURSES]

    def assignments(self, course_id):
        return self.rows.get(course_id, [])

    def announcements(self, ids, start, end):
        return []


def _fake_transport(request, timeout):
    """가짜 LLM: 분류는 모름, 개입은 보냄."""
    schema = json.loads(request.data)["format"]["properties"]
    if "choice" in schema:
        answer = {"choice": "unknown", "confidence": "low", "reason": "데모"}
    else:
        answer = {"send": True, "reason": "데모", "message": "{todo} 지금 해볼까요?"}
        answer = {name: answer[name] for name in schema}
    body = {"message": {"content": json.dumps(answer, ensure_ascii=False)},
            "done": True, "done_reason": "stop"}
    return 200, {}, json.dumps(body).encode()


class DemoApp(web.App):
    def __init__(self, demo):
        super().__init__(demo.store, demo.cfg, demo.clock, demo._open,
                         lambda: demo.probe.windows)
        self.demo = demo

    def handle(self, method, path, headers, body):
        if not path.startswith("/demo/"):
            return super().handle(method, path, headers, body)
        port = self.cfg.web_port
        if headers.get("Host") not in tuple(f"{host}:{port}" for host in HOST_HEADERS):
            return self._reply(403, "거절")
        if method == "GET" and path == "/demo/eval":
            text = evaluate.render(evaluate.report(self.store, self.cfg, self.clock.now()))
            return self._reply(200, self._document(
                f'<p><a href="/">할 일</a></p><pre>{html.escape(text)}</pre>'))
        fields = {k: v[0] for k, v in parse_qs(body.decode("utf-8", "replace")).items()}
        if method != "POST" or fields.get("token") != self.token:
            return self._reply(403, "거절")
        if path == "/demo/scene" and fields.get("scene") in SCENES:
            self.demo.scene(fields["scene"])
        elif path == "/demo/run":
            minutes = fields.get("minutes", "")
            if not (minutes.isdecimal() and 0 < int(minutes) <= MAX_RUN_MIN):
                return self._reply(400, f"1~{MAX_RUN_MIN}분")
            self.demo.run(int(minutes))
        elif path == "/demo/routine":
            number = fields.get("id", "")
            if not any(str(r["id"]) == number for r in self.store.routines()):
                return self._reply(404, "없는 반복 일")
            self.demo.goto_routine(int(number))
        else:
            return self._reply(400, "거절")
        return 303, {**web._HEADERS, "Location": "/"}, b""

    def _page(self):
        return super()._page().replace("</header>", "</header>" + self._panel(), 1)

    def _panel(self):
        now = self.clock.now()
        scenes = "".join(self._form("/demo/scene", name, scene=key)
                         for key, name in SCENES.items())
        runs = "".join(self._form("/demo/run", f"{n}분 돌리기", minutes=n) for n in (1, 5, 30))
        last = self.store.activity_between(now - timedelta(minutes=1), now)
        current = f"{last[-1].category or '제외'} {last[-1].todo_key or ''}" if last else "-"
        tendencies = self.demo.tendencies()
        levels = [f"<li>{name}: {_TENDENCY[tendencies[kind]]}</li>"
                  for kind, name in _KINDS.items()]
        jumps = []
        for row in self.store.routines():
            name = html.escape(f"{routine.label(self.store, row['kind'], row['value'])} "
                               f"{row['minute'] // 60:02d}:{row['minute'] % 60:02d}")
            levels.append(f"<li>{name}: {_TENDENCY[tendencies['routine:' + str(row['id'])]]}</li>")
            if row["answer"] == 1 and row["active"]:
                jumps.append(self._form("/demo/routine", f"{name} 시각으로", id=row["id"]))

        def listed(title, items):
            body = "".join(f"<li>{html.escape(str(i))}</li>" for i in items[-5:])
            return f"<h3>{title}</h3><ul>{body}</ul>"

        return (f"<h2>데모 조작판</h2><p>데모 시각 {now:%m-%d %H:%M} · 장면 "
                f"{SCENES[self.demo.probe.scene]} · 지금 분류 {html.escape(current)}</p>"
                f"{scenes}{runs}{''.join(jumps)}"
                f"<h3>개입 정도 (반응에 따라)</h3><ul>{''.join(levels)}</ul>"
                f"{listed('알림', self.demo.alerts)}"
                f"{listed('열었을 것', [Path(t).name for t in self.demo.opened])}"
                '<p><a href="/demo/eval">평가 보기</a></p><hr>')


class Demo:
    def __init__(self, folder, now=None, ollama=False):
        folder = Path(folder)
        real = (PROJECT_ROOT / "data").resolve()
        if folder.resolve() == real or real in folder.resolve().parents:
            raise ValueError("데모는 실제 data/ 폴더를 쓸 수 없어요.")
        folder.mkdir(parents=True, exist_ok=True)
        now = now or datetime.now(KST).replace(hour=10, minute=0, second=0, microsecond=0)
        self.cfg = dataclasses.replace(
            load_config(None), data_dir=folder, search_folders=(), browser_history_dirs=(),
            lms_url=LMS_URL, web_port=PORT, work_hours=("00:00-24:00",), class_times=())
        self.clock = DemoClock(now)
        self.store = Store.open(folder)
        self.opened, self.alerts = [], []
        self._desk = _Desk(folder)
        self.probe = DemoProbe(self.clock, self._desk)
        lms = _LMS(now)
        lms_sync.sync(lms, self.store, now)
        self._seed(now)
        routine.update(self.store, self.cfg, now)
        coach.set_level(self.store, decide.NORMAL)

        llm = LLM(self.store, self.cfg, self.clock,
                  transport=None if ollama else _fake_transport)
        judge = Judge(self.store, self.cfg, llm=llm, run=lambda work: work())
        self.coach = coach.Coach(
            self.store, self.cfg, self.clock, notify=self.alerts.append, opener=self._open,
            list_windows=lambda: self.probe.windows, lms=lms, judge=judge, llm=llm)
        self.coach.holding = False  # 장면을 누르면 바로 보이게 (틈을 기다리지 않는다)
        recent = [(path, now) for path in self._desk.paths.values()]
        self._recorder = _Recorder(self.cfg, self.store, self.probe, self.clock,
                                   recent=lambda: recent, coach=self.coach, judge=judge)
        self.app = DemoApp(self)

    def _open(self, target, program=None):
        self.opened.append(target)

    def _seed(self, now):
        """오늘 전 21일. 날마다 비슷한 시각에 같은 일을 한다."""
        rng = random.Random(40)
        step = timedelta(seconds=self.cfg.interval_sec)
        key = "lms:101"
        for back in range(21, 0, -1):
            day = (now - timedelta(days=back)).replace(hour=0, minute=0, second=0, microsecond=0)
            for hour, minutes, scene, weekdays_only in DAY:
                if weekdays_only and day.weekday() >= 5:
                    continue
                start = day + timedelta(hours=hour, minutes=rng.randint(0, 6))
                front, others, audio = self._desk.scenes[scene]
                records = [Record(start + step * i, front.app, front.title, "active", "input",
                                  audio) for i in range(minutes * 60 // self.cfg.interval_sec)]
                self.store.insert_records(records)
                activities = session.process(self.store, self.cfg, records)
                self.store.add_judgments(
                    [(a.ts, a.category, a.todo_key, a.rule, False) for a in activities])
                windows = [(w, f"{REPORT}.docx" if w.app == "winword.exe" else None)
                           for w in (front, *others)]
                for moment in (records[0].ts, records[-1].ts):
                    self.store.track_windows(windows, moment, 86400)
                if scene == "task":
                    name = f"{REPORT}.docx"
                    self.store.link_file(key, name, start)
                    self.store.save_file(name, self._desk.paths[name], start)

    def scene(self, name):
        if name not in SCENES:
            raise ValueError(name)
        self.probe.scene = name

    def run(self, minutes):
        for _ in range(int(minutes * 60 // self.cfg.interval_sec)):
            self._recorder.tick()
            self.clock.advance(self.cfg.interval_sec)

    def goto_routine(self, number):
        """그 반복 일의 다음 시각으로 건너뛰고, 아무것도 안 하는 채로 2분 돌린다."""
        row = next(r for r in self.store.routines() if r["id"] == number)
        now = self.clock.now()
        target = now.replace(hour=row["minute"] // 60, minute=row["minute"] % 60,
                             second=0, microsecond=0)
        while target <= now or not decide._routine_day(row, target):
            target += timedelta(days=1)
        self.clock.current = target
        self._recorder._last_ts = None  # 건너뛴 시간은 절전으로 채우지 않는다
        self.probe.scene = "idle"
        self.run(2)

    def tendencies(self) -> dict:
        context = self.coach._context(self.clock.now(), None)
        found = {kind: decide.tendency(context, kind, None) for kind in _KINDS}
        for row in self.store.routines():
            target = f"routine:{row['id']}"
            found[target] = decide.tendency(context, "routine", target)
        return found

    def close(self):
        self.store.close()


def serve(port=PORT, ollama=False) -> int:
    with tempfile.TemporaryDirectory(prefix="deskmate-demo-") as folder:
        print("가짜 3주치 기록을 만드는 중…", flush=True)
        demo = Demo(folder, ollama=ollama)
        try:
            server = start(demo, port)
        except OSError as e:
            print(f"포트 {port} 를 열 수 없어요: {type(e).__name__}")
            demo.close()
            return 1
        print(f"데모: http://127.0.0.1:{server.server_port}/  (끝내기 Ctrl+C)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
            demo.close()
    return 0


def start(demo, port):
    """127.0.0.1 서버를 만든다. port 0 이면 빈 포트."""
    server = web.make_server(demo.app, port)
    demo.cfg = demo.app.cfg = dataclasses.replace(demo.cfg, web_port=server.server_port)
    return server
