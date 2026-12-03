"""할 일 목록, 추가, "시작" 버튼이 있는 로컬 페이지 (요구사항 13, 21, 39). 127.0.0.1 에만 연다."""
import html
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

from . import coach, control, decide, launcher, resume, routine, session, todos
from .config import WEEKDAYS

PAGE_TITLE = "DeskMate 할 일"
MAX_BODY = 4096
QUICK_TITLE = "그냥 공부"
_BUTTONS = (("start", "지금 시작"), ("later", "30분 뒤에"), ("rest", "지금은 쉴래"),
            ("study", "이건 공부 중이야"), ("stop", "오늘은 그만"))
_LEVELS = dict(zip(decide.LEVELS, ("조용히", "보통", "빡빡하게")))
_UNITS = {"daily": "매일", "weekdays": "평일"}
_HEADERS = {
    "Content-Type": "text/html; charset=utf-8",
    "Cache-Control": "no-store",
    # 다른 페이지가 틀에 넣고 버튼을 누르게 하지 못하게 한다.
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'none'; form-action 'self'; frame-ancestors 'none'",
}


class App:
    def __init__(self, store, cfg, clock, opener, list_windows, resolve=None, playing=None):
        self.resolve = resolve  # 열기 전에 주소를 찾는다
        self.playing = playing  # () -> 재생 중인 MediaSession
        self.store = store
        self.cfg = cfg
        self.clock = clock
        self.opener = opener
        self.list_windows = list_windows
        self.token = secrets.token_urlsafe(32)

    def handle(self, method, path, headers, body) -> tuple[int, dict, bytes]:
        port = self.cfg.web_port
        # 다른 이름으로 들어온 요청(DNS 바꿔치기)은 거절한다.
        if headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return self._reply(403, "거절")
        if method == "GET" and path == "/":
            return self._reply(200, self._page())
        posts = {"/start": self._open, "/resume": self._open, "/react": self._react,
                 "/level": self._level, "/routine": self._routine,
                 "/add": self._add, "/quick": self._quick}
        if method != "POST" or path not in posts:
            return self._reply(404, "없음")

        form = parse_qs(body.decode("utf-8", "replace"))
        token = form.get("token", [""])[0]
        if not secrets.compare_digest(token.encode(), self.token.encode()):
            return self._reply(403, "거절")
        fields = {name: values[0] for name, values in form.items()}
        return posts[path](path, fields, self.clock.now()) or (
            303, {**_HEADERS, "Location": "/"}, b"")

    def _open(self, path, fields, now):
        # 요청에서는 할 일 key 만 받는다. 열 대상은 저장된 기록에서 정한다.
        key = fields.get("key", "")
        if key not in {t.key for t in self._todos()}:
            return self._reply(404, "없는 할 일")
        self._resolve_urls()
        windows = self.list_windows()
        coach.accept_by_start(self.store, key, now)
        if path == "/start":
            launcher.launch(self.store, self.cfg, key, now, windows, self.opener,
                            playing=self._playing())
        else:  # 이어하기는 브라우저가 닫힌 경우에만 주소를 연다
            resume.accept(self.store, self.cfg, key, now, windows, self.opener)

    def _add(self, path, fields, now):
        course = fields.get("course") or None
        if course is not None and course not in self.store.course_names():
            return self._reply(400, "없는 과목")
        date, time = fields.get("date", ""), fields.get("time", "")
        if time and not date:
            return self._reply(400, "시간만으로는 마감을 정할 수 없음")
        due = f"{date}T{time}" if time else date or None
        try:
            todos.add(self.store, fields.get("title", ""), due=due, course=course)
        except todos.TodoError:
            return self._reply(400, "제목이나 마감 형식이 잘못됨")

    def _quick(self, path, fields, now):
        title = fields.get("title", "").strip() or QUICK_TITLE
        with self.store.locked():  # 만들고 시작하기 전의 임시 할 일은 끝난 것으로 보인다
            session.start(self.store, todos.add(self.store, title, kind=todos.TEMP), now)
        if fields.get("study") == "1":
            control.set_hand_study(self.store, True)

    def _playing(self):
        return self.playing() if self.playing else ()

    def _react(self, path, fields, now):
        button, number = fields.get("button", ""), _number(fields.get("id"))
        windows, playing = (), ()
        if button == "start":
            self._resolve_urls()
            windows, playing = self.list_windows(), self._playing()
        if not coach.react(self.store, self.cfg, number, button, now, windows, self.opener,
                           playing=playing):
            return self._reply(404, "답할 수 없는 제안")

    def _level(self, path, fields, now):
        value = fields.get("level", "")
        if value not in decide.LEVELS:
            return self._reply(400, "알 수 없는 관리 정도")
        coach.set_level(self.store, value)

    def _routine(self, path, fields, now):
        number, answer = _number(fields.get("id")), fields.get("answer", "")
        row = next((r for r in self.store.routines() if r["id"] == number), None)
        if row is None:
            return self._reply(404, "없는 반복 일")
        if answer in ("yes", "no") and row["answer"] is None:
            routine.answer(self.store, number, answer == "yes", now)
        elif answer == "stop" and row["answer"] == 1:
            routine.stop(self.store, number, now)
        else:
            return self._reply(400, "거절")

    def _resolve_urls(self):
        if self.resolve is None:
            return
        try:
            self.resolve()
        except Exception as e:  # 주소를 못 찾아도 나머지는 연다. 문구에는 경로가 섞일 수 있다.
            self.store.add_event(self.clock.now(), "history_error", type(e).__name__)

    def _todos(self):
        items = todos.list_todos(self.store, now=self.clock.now())
        return [t for t in items if not t.done]

    def _reply(self, status, text):
        return status, dict(_HEADERS), text.encode("utf-8")

    def _form(self, path, label, inputs="", **values):
        hidden = "".join(
            f'<input type="hidden" name="{name}" value="{html.escape(str(value))}">'
            for name, value in {"token": self.token, **values}.items())
        return (f'<form method="post" action="{path}">{hidden}{inputs}'
                f"<button>{label}</button></form>")

    def _add_forms(self):
        options = "".join(f'<option value="{name}">{name}</option>'
                          for name in map(html.escape, self.store.course_names()))
        add = ('<label>제목 <input name="title" required maxlength="200"></label> '
               '<label>마감 <input type="date" name="date"></label> '
               '<input type="time" name="time" aria-label="마감 시각"> '
               '<label>과목 <select name="course"><option value="">없음</option>'
               f"{options}</select></label> ")
        quick = ('<label>제목(비워도 됨) <input name="title" maxlength="200"></label> '
                 '<label><input type="checkbox" name="study" value="1"> 공부 모드도 켜기</label> ')
        return (f"{self._form('/quick', '그냥 공부 시작', quick)}"
                f"<h2>할 일 추가</h2>{self._form('/add', '추가', add)}")

    def _line(self, todo):
        text = html.escape(todo.title)
        if todo.kind == todos.TEMP:
            text += " [임시]"
        if todo.course:
            text += f" ({html.escape(todo.course)})"
        if todo.due:
            text += f" · {todo.due:%m-%d %H:%M}"
        return f"<li>{text}{self._form('/start', '시작', key=todo.key)}</li>"

    def _page(self):
        lines = "".join(self._line(t) for t in self._todos())
        return ('<!doctype html><html lang="ko"><meta charset="utf-8">'
                f"<title>{PAGE_TITLE}</title><h1>{PAGE_TITLE}</h1>"
                f"{self._suggestions()}{self._offers()}<ul>{lines}</ul>{self._add_forms()}"
                f"{self._routines()}{self._levels()}</html>")

    def _suggestions(self):
        parts = []
        for row in coach.open_suggestions(self.store, self.clock.now()):
            buttons = "".join(self._form("/react", label, id=row["id"], button=name)
                              for name, label in _BUTTONS)
            parts.append(f"<p>{html.escape(row['message'])}</p>{buttons}")
        return "".join(parts)

    def _levels(self):
        current = coach.level(self.store)
        buttons = "".join(self._form("/level", label, level=value)
                          for value, label in _LEVELS.items())
        return f"<h2>관리 정도: {_LEVELS[current]}</h2>{buttons}"

    def _routines(self):
        lines = []
        for row in self.store.routines():
            wanted = row["answer"] is None or (row["answer"] == 1 and row["active"])
            if not wanted or not routine.allowed(self.store, self.cfg, row):
                continue
            unit = _UNITS.get(row["unit"]) or f"{WEEKDAYS[row['weekday']]}요일"
            name = html.escape(routine.label(self.store, row["kind"], row["value"]))
            when = f"{row['minute'] // 60:02d}:{row['minute'] % 60:02d}"
            if row["answer"] is None:
                buttons = (self._form("/routine", "맞다", id=row["id"], answer="yes")
                           + self._form("/routine", "아니다", id=row["id"], answer="no"))
            else:
                buttons = self._form("/routine", "그만 챙기기", id=row["id"], answer="stop")
            lines.append(f"<li>{unit} {when} · {name}{buttons}</li>")
        return f"<h2>반복 일</h2><ul>{''.join(lines)}</ul>" if lines else ""

    def _offers(self):
        offer = self.store.latest_resume_offer()
        if offer is None:
            return ""
        todo = next((t for t in self._todos() if t.key == offer["todo_key"]), None)
        if todo is None or todo.submitted:
            return ""
        if any(r["kind"] == "resume" and r["target"] == todo.key
               for r in coach.open_suggestions(self.store, self.clock.now())):
            return ""  # 위의 제안 버튼으로 충분하다
        return (f"<p>{html.escape(resume.message(todo.title))}</p>"
                f"{self._form('/resume', '다시 열기', key=todo.key)}")


def _number(text) -> int:
    """정수가 아니면 없는 id(-1)."""
    return int(text) if text and text.isascii() and text.isdigit() and len(text) < 19 else -1


def make_server(app, port) -> HTTPServer:
    class Handler(BaseHTTPRequestHandler):
        timeout = 5

        def _serve(self):
            try:
                length = min(max(int(self.headers.get("Content-Length") or 0), 0), MAX_BODY)
                body = self.rfile.read(length) if self.command == "POST" else b""
                status, headers, content = app.handle(self.command, self.path, self.headers, body)
            except Exception:
                status, headers, content = 500, dict(_HEADERS), "오류".encode()
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        do_GET = do_POST = _serve

        def log_message(self, *args):  # pythonw 에는 stderr 가 없다
            pass

    class Server(HTTPServer):
        allow_reuse_address = False  # 윈도우에서는 같은 포트를 남이 함께 잡을 수 있게 된다

    return Server(("127.0.0.1", port), Handler)
