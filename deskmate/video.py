"""영상용 데모 (PLAN.md ⑰): `python -m deskmate demo --video`.

공용 폴더의 DeskMate-demo 안에 있는 가짜 파일과 데이터만 쓴다. [시작]은 그 파일과 정해 둔
공개 페이지를 실제로 연다. config.toml, .env, data/, 최근 파일, 다운로드 폴더는 보지 않는다.
"""
import dataclasses
import html
import os
import subprocess
import sys
import threading
import time
import zipfile
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs

from . import (appwindow, coach, control, decide, estimate, launcher, mini, notify, resume,
               session, timing, todos, tray, web)
from .config import PROJECT_ROOT, load_config
from .models import Activity, Record, Window
from .recorder import SystemClock
from .store import Store, to_text

PORT = 8766
PAGES = ("https://ko.wikipedia.org/wiki/%EC%9D%B4%EC%82%B0%EC%88%98%ED%95%99",
         "https://en.wikipedia.org/wiki/Essay")
SCENES = {"plan": "계획 시각 도착", "resume": "쉬다 돌아오기", "routine": "반복 일 질문",
          "similar": "비슷한 이름", "finish": "끝낸 틈에 제안", "first": "처음 하는 일"}
_NEXT = {
    "plan": "파일이 열리고 알림이 온다. 미니 아이콘이나 창에서 [취소]를 누른다.",
    "resume": "알림이나 창에서 [지금 시작]을 누른다.",
    "routine": "창을 열어 [맞다] 또는 [아니다]를 누른다.",
    "similar": "\"이산구조 과제 4\"의 [시작]을 누르고 [맞아]를 누른다.",
    "finish": "창에서 [끝내기]를 누르고 창을 최소화한다. 미니 아이콘에 숫자가 뜬다.",
    "first": "\"이산구조 퀴즈 준비\"의 [시작]을 누른다.",
}
PDF, DOCX = "이산구조 과제 3.pdf", "영어 에세이 초안.docx"
NOTE = "이산구조 강의 노트.txt"
_TEXTS = {
    PDF: ("이산구조 과제 3", "1. 수학적 귀납법으로 1부터 n까지의 합을 증명하시오.",
          "2. 그래프의 모든 꼭짓점 차수의 합이 짝수임을 보이시오."),
    DOCX: ("영어 에세이 초안", "Why do we keep putting things off?",
           "Starting is often the hardest part."),
    NOTE: ("이산구조 강의 노트", "집합, 관계, 함수", "귀납법은 기초 단계와 귀납 단계로 나눈다."),
}


def default_folder() -> Path:
    return Path(os.environ.get("PUBLIC") or "C:/Users/Public") / "DeskMate-demo"


_STOP = "stop"  # 이 파일이 생기면 데모를 끝낸다


def request_stop(folder=None):
    folder = Path(folder or default_folder())
    folder.mkdir(parents=True, exist_ok=True)
    (folder / _STOP).write_text("stop", encoding="utf-8")


def _write_pdf(path, lines):
    from PIL import Image, ImageDraw, ImageFont

    def font(size):
        try:
            return ImageFont.truetype("malgun.ttf", size)
        except OSError:
            return ImageFont.load_default()

    page = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(page)
    draw.text((120, 140), lines[0], fill="black", font=font(56))
    for number, line in enumerate(lines[1:]):
        draw.text((120, 300 + number * 90), line, fill="black", font=font(32))
    page.save(path, "PDF", resolution=150)


def _write_docx(path, lines):
    body = "".join(f"<w:p><w:r><w:t>{html.escape(line)}</w:t></w:r></w:p>" for line in lines)
    parts = {
        "[Content_Types].xml":
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
            'relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/'
            'vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        "_rels/.rels":
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/document.xml":
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{body}</w:body></w:document>",
    }
    with zipfile.ZipFile(path, "w") as made:
        for name, text in parts.items():
            made.writestr(name, '<?xml version="1.0" encoding="UTF-8"?>' + text)


def _make_files(folder):
    folder.mkdir(parents=True, exist_ok=True)
    writers = {PDF: _write_pdf, DOCX: _write_docx}
    for name, lines in _TEXTS.items():
        path = folder / name
        if path.exists():  # 열려 있는 파일은 다시 쓰지 않는다
            continue
        if name in writers:
            writers[name](path, lines)
        else:
            path.write_text("\r\n".join(lines), encoding="utf-8-sig")


class VideoApp(web.App):
    def __init__(self, video):
        listed = lambda: estimate.candidates([], [str(video.files)])
        super().__init__(video.store, video.cfg, video.clock, video.open, lambda: (),
                         config_path=video.files / NOTE, guess=listed)
        self.video = video

    def handle(self, method, path, headers, body):
        if not path.startswith("/video/"):
            return super().handle(method, path, headers, body)
        port = self.cfg.web_port
        if headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return self._reply(403, "거절")
        if method == "GET" and path == "/video/panel":
            return self._reply(200, self._panel())
        fields = {k: v[0] for k, v in parse_qs(body.decode("utf-8", "replace")).items()}
        if method != "POST" or fields.get("token") != self.token:
            return self._reply(403, "거절")
        if path == "/video/off":
            request_stop(self.video.folder)
            return 303, {**web._HEADERS, "Location": "/video/panel"}, b""
        if path != "/video/scene" or fields.get("scene") not in SCENES:
            return self._reply(400, "거절")
        self.video.scene(fields["scene"])
        return 303, {**web._HEADERS, "Location": "/video/panel"}, b""

    def _panel(self):
        buttons = "".join(
            f"<p>{self._form('/video/scene', name, scene=key)}"
            f"<span class='note'>{html.escape(_NEXT[key])}</span></p>"
            for key, name in SCENES.items())
        buttons += self._form("/video/off", "데모 끄기", style="danger")
        return self._document(buttons).replace(f"<title>{web.PAGE_TITLE}</title>",
                                               "<title>데모 조작판</title>")


class Video:
    """open_target(대상, 프로그램) 과 notify(문구)는 실제 것이거나 테스트의 가짜."""

    def __init__(self, folder, clock, open_target, notify):
        folder = Path(folder).resolve()
        real = (PROJECT_ROOT / "data").resolve()
        if folder == real or real in folder.parents:
            raise ValueError("데모는 실제 data/ 폴더를 쓸 수 없어요.")
        self.folder, self.files = folder, folder / "파일"
        self.clock, self._open_target, self._notify = clock, open_target, notify
        _make_files(self.files)
        self.cfg = dataclasses.replace(
            load_config(None), data_dir=folder / "data", search_folders=(str(self.files),),
            browser_history_dirs=(), lms_url="", web_port=PORT, work_hours=("00:00-24:00",),
            class_times=(), exclude_words=())
        self.store = Store.open(self.cfg.data_dir)
        self._lock = threading.RLock()
        self.reset()
        self.app = VideoApp(self)

    def open(self, target, program=None):
        """데모 파일 폴더 안의 파일과 정해 둔 공개 주소만 연다."""
        if target not in PAGES:
            path = Path(target).resolve()
            if "://" in str(target) or self.files not in path.parents:
                raise ValueError("데모에서 열 수 없는 대상")
        self._open_target(target, program)

    def _coach(self):
        return coach.Coach(self.store, self.cfg, self.clock, notify=self._notify,
                           opener=self.open, list_windows=lambda: ())

    def reset(self):
        """처음 상태: 할 일 4개, 둘은 파일과 웹 페이지를 배운 상태."""
        self.store.wipe_all(include_todos=True)
        control.set_paused(self.store, False, self.clock.now())
        coach.set_level(self.store, decide.NORMAL)
        now = self.clock.now()

        def add(title, days, course):
            due = (now + timedelta(days=days)).strftime("%Y-%m-%dT23:59")
            return todos.add(self.store, title, due=due, course=course)

        self.math = add("이산구조 과제 3", 2, "이산구조")
        self.essay = add("영어 에세이", 5, "영어")
        add("이산구조 과제 4", 9, "이산구조")
        add("이산구조 퀴즈 준비", 12, "이산구조")
        for key, name, page, back in ((self.math, PDF, PAGES[0], 3), (self.essay, DOCX, PAGES[1], 2)):
            self._learn(key, name, page, now - timedelta(days=back))

    def _seed(self, start, minutes, category, key, app, title, file=None):
        step = timedelta(seconds=self.cfg.interval_sec)
        times = [start + step * i for i in range(minutes * 60 // self.cfg.interval_sec)]
        self.store.insert_records([Record(t, app, title, "active", "input") for t in times])
        self.store.add_activities([Activity(t, category, key, 5, file) for t in times])

    def _learn(self, key, name, page, start, minutes=10):
        """start 부터 minutes 분 동안 그 파일과 웹 페이지로 그 일을 한 기록."""
        path = str(self.files / name)
        app = "winword.exe" if name.endswith(".docx") else "msedge.exe"
        self._seed(start, minutes, "task", key, app, name, name)
        self.store.link_file(key, name, start)
        self.store.save_file(name, path, start)
        window = Window(app, "", name)
        for moment in (start, start + timedelta(minutes=minutes, seconds=-5)):
            self.store.track_windows([(window, name)], moment, 86400)
        self.store.track_windows([], start + timedelta(minutes=minutes), 86400)
        for number in range(24):
            self.store.see_web_tab(key, "msedge.exe", page, "front",
                                   start + timedelta(seconds=5 * number), 10)
        for tab in self.store.web_tabs(key):
            self.store.set_web_tab_url(tab["id"], page)

    def scene(self, name):
        if name not in SCENES:
            raise ValueError(name)
        with self._lock:
            self.reset()
            getattr(self, f"_scene_{name}")(self.clock.now())

    def pulse(self):
        """모아 둔 제안을 틈이 생기면 건넨다. 다른 판단은 장면 버튼에서만 한다."""
        with self._lock:
            self._coach()._deliver(self.clock.now())

    def _scene_plan(self, now):
        minute = now.hour * 60 + now.minute
        item = {"start": minute, "minutes": 60, "kind": "todo", "key": self.math,
                "title": "이산구조 과제 3", "why": "마감 2일",
                "text": f"{now:%H:%M} 이산구조 과제 3 1시간"}
        self.store.save_day_plan(str(now.date()), 1, "accepted", [item])
        self._coach().tick()

    def _scene_resume(self, now):
        rest = now - timedelta(minutes=10)
        self._learn(self.essay, DOCX, PAGES[1], rest - timedelta(minutes=15), 15)
        self._seed(rest, 10, "rest", None, "msedge.exe", "가짜 영상")
        self._coach().offer_resume(self.essay, rest, now)

    def _scene_routine(self, now):
        self.store.add_routine({
            "id": 1, "kind": "todo", "value": self.essay, "unit": "daily", "weekday": None,
            "minute": now.hour * 60 + now.minute, "duration_min": 30, "days": 5,
            "found_ts": to_text(now), "answer": None, "answered_ts": None, "active": 1})

    def _scene_similar(self, now):
        pass  # "이산구조 과제 4"의 [시작]을 누르면 묻는다

    def _scene_first(self, now):
        pass  # 배운 것이 없는 "이산구조 퀴즈 준비"의 [시작]

    def _scene_finish(self, now):
        session.start(self.store, self.essay, now - timedelta(minutes=20))
        choice = decide.Choice(decide.ASK, "next", self.math,
                               decide.situation("next", now, self.math), "하던 것을 끝냄")
        timing.save(self.store, {
            "since": to_text(now - timedelta(seconds=1)), "choice": dataclasses.asdict(choice),
            "message": "지금 이산구조 과제 3 할까요?", "reviewed": None})

    def stopping(self) -> bool:
        return (self.folder / _STOP).exists()

    def clear_stop(self):
        (self.folder / _STOP).unlink(missing_ok=True)

    def close(self):
        self.store.close()


# ---- 실제 실행 ----

def _real_open(folder):
    """PDF 와 웹은 데모 전용 Edge 프로필로(내 탭과 북마크가 안 보이게), 나머지는 연결 프로그램."""
    def open_target(target, program=None):
        import comtypes

        comtypes.CoInitialize()
        url = target if target in PAGES else (
            Path(target).as_uri() if target.lower().endswith(".pdf") else None)
        edge = appwindow.edge_path()
        if url and edge:
            subprocess.Popen([edge, f"--user-data-dir={folder / 'web-profile'}",
                              "--no-first-run", "--no-default-browser-check", url])
        else:
            launcher.os_open(target)

    return open_target


def _toast(message):
    def send():
        try:  # 누를 곳이 없는 주소: 알림을 눌러도 진짜 화면이나 내 브라우저가 열리지 않는다
            notify.show_toast("deskmate-video:none", message)
        except Exception as e:
            print(f"알림 실패: {type(e).__name__}")

    threading.Thread(target=send, daemon=True).start()


def mcp(folder=None) -> int:
    """데모 데이터를 보는 MCP 서버. 조작판이 만든 상태를 그대로 읽는다(초기화하지 않는다)."""
    import comtypes  # noqa: F401  메인 스레드에서 먼저

    from . import mcp_server

    folder = Path(folder or default_folder())
    cfg = dataclasses.replace(load_config(None), data_dir=folder / "data", lms_url="",
                              browser_history_dirs=(), exclude_words=())
    store = Store.open(cfg.data_dir)
    opener = _real_open(folder)
    server = mcp_server.build(store, cfg, SystemClock(), opener, lambda: (),
                              resolve=None, playing=None)
    server.run("stdio")
    return 0


def _take_over() -> bool:
    """진짜 DeskMate 를 끄고 기록기 잠금을 잡는다. 켜져 있었으면 True."""
    from . import winapi

    if winapi.acquire_single_instance("Local\\DeskMate-recorder"):
        return False
    subprocess.run([sys.executable, "-m", "deskmate", "stop"], cwd=PROJECT_ROOT, check=True)
    for _ in range(60):
        time.sleep(2)
        if winapi.acquire_single_instance("Local\\DeskMate-recorder"):
            return True
    raise SystemExit("진짜 DeskMate 가 꺼지지 않았어요. 데모를 켜지 않았어요.")


def serve(port=PORT) -> int:
    from . import winapi

    folder = default_folder()
    was_running = _take_over()
    try:
        video = Video(folder, SystemClock(), _real_open(folder), _toast)
        video.clear_stop()
        video.cfg = video.app.cfg = dataclasses.replace(video.cfg, web_port=port)
        server = web.make_server(video.app, port)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{port}/"
        profile = video.cfg.data_dir / "edge-profile"

        def open_page():
            appwindow.show(base, web.PAGE_TITLE, focus=winapi.focus_window,
                           fallback=launcher.os_open, resize=winapi.resize_window,
                           profile=profile)

        open_page()
        subprocess.Popen([appwindow.edge_path(), f"--app={base}video/panel",
                          f"--user-data-dir={profile}", "--no-first-run"])
        mini.start(video.cfg.data_dir)
        icon = winapi.TrayIcon(tray.Controls(video.store, video.clock, open_page),
                               on_error=lambda e: None)
        icon.start()
        print("영상용 데모가 켜졌어요. 끄기: 조작판의 [데모 끄기] 또는 demo --stop", flush=True)
        try:
            while not video.stopping():
                time.sleep(1)
                video.pulse()
        except KeyboardInterrupt:
            pass
        finally:
            icon.stop()
            server.shutdown()
            server.server_close()
            video.close()
    finally:
        if was_running:  # 미니 아이콘은 이 프로세스가 끝나면 스스로 닫힌다
            print("진짜 DeskMate 를 다시 켭니다.", flush=True)
            # 이 프로세스가 잠금을 놓은 뒤에 켠다
            subprocess.Popen("cmd /c ping -n 6 127.0.0.1 >nul & schtasks /Run /TN DeskMate",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return 0
