"""할 일 목록, 추가, "시작" 버튼이 있는 로컬 페이지 (요구사항 13, 21, 39). 127.0.0.1 에만 연다."""
import base64
import hashlib
import html
import json
import secrets
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

from . import (coach, control, decide, environment, judge, labels, launcher, resume,
               routine, session, todos, totals)
from .config import WEEKDAYS
from .privacy import has_excluded_word
from .store import from_text, to_text

PAGE_TITLE = "DeskMate 할 일"
MAX_BODY = 4096
QUICK_TITLE = "그냥 공부"
_BUTTONS = (("start", "지금 시작"), ("later", "30분 뒤에"), ("rest", "지금은 쉴래"),
            ("study", "이건 공부 중이야"), ("stop", "오늘은 그만"))
_ASK_BUTTONS = (("yes", "맞다"), ("no", "아니다"))
_LEVELS = dict(zip(decide.LEVELS, ("조용히", "보통", "빡빡하게")))
_FIRST_TIME = "처음이라 열 게 없어요. 이제부터 기억할게요"
# 지난 분을 올린다. 서버와 브라우저의 시계 차이를 타지 않게 지난 초에서 이어 센다.
_SCRIPT = ('const e=document.getElementById("min");'
           'const t=Date.now()-e.dataset.sec*1000;'
           'setInterval(()=>{e.textContent=Math.floor((Date.now()-t)/60000)},1000)')
_SCRIPT_HASH = base64.b64encode(hashlib.sha256(_SCRIPT.encode()).digest()).decode()
_UNITS = {"daily": "매일", "weekdays": "평일"}
_HEADERS = {
    "Content-Type": "text/html; charset=utf-8",
    "Cache-Control": "no-store",
    # 다른 페이지가 틀에 넣고 버튼을 누르게 하지 못하게 한다.
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": (f"default-src 'none'; script-src 'sha256-{_SCRIPT_HASH}'; "
                                "form-action 'self'; frame-ancestors 'none'"),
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
        self._notice = ""  # 다음 화면에 한 번만 보일 문구

    def handle(self, method, path, headers, body) -> tuple[int, dict, bytes]:
        port = self.cfg.web_port
        # 다른 이름으로 들어온 요청(DNS 바꿔치기)은 거절한다.
        if headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return 403, dict(_HEADERS), "거절".encode()
        if method == "GET" and path == "/":
            return self._reply(200, self._page())
        if method == "GET" and path == "/decisions":
            return self._reply(200, self._decisions())
        if method == "GET" and path == "/label":
            return self._reply(200, self._label_page())
        posts = {"/start": self._open, "/resume": self._open, "/react": self._react,
                 "/level": self._level, "/routine": self._routine,
                 "/add": self._add, "/quick": self._quick,
                 "/finish": self._finish, "/study_off": self._study_off,
                 "/label": self._label, "/label/sample": self._label_sample}
        if method != "POST" or path not in posts:
            return self._reply(404, "없음")

        form = parse_qs(body.decode("utf-8", "replace"))
        token = form.get("token", [""])[0]
        if not secrets.compare_digest(token.encode(), self.token.encode()):
            return self._reply(403, "오래된 페이지라 아무것도 하지 않았어요. DeskMate가 다시 "
                                    "시작되면 전에 열어 둔 페이지의 버튼은 동작하지 않아요. "
                                    "새로고침한 뒤 다시 눌러 주세요.")
        fields = {name: values[0] for name, values in form.items()}
        try:
            refused = posts[path](path, fields, self.clock.now())
        except Exception as e:  # 문구에는 경로나 제목이 섞일 수 있어 종류만 남긴다
            self.store.add_event(self.clock.now(), "web_error", type(e).__name__)
            return self._reply(500, f"처리하지 못했어요 (오류: {type(e).__name__})")
        back = "/label" if path.startswith("/label") else "/"
        return refused or (303, {**_HEADERS, "Location": back}, b"")

    def _open(self, path, fields, now):
        # 요청에서는 할 일 key 만 받는다. 열 대상은 저장된 기록에서 정한다.
        key = fields.get("key", "")
        todo = next((t for t in self._todos() if t.key == key), None)
        if todo is None:
            return self._reply(404, "목록에 없는 할 일이에요. 끝났거나 지워졌을 수 있어요.")
        self._resolve_urls()
        windows = self.list_windows()
        coach.accept_by_start(self.store, key, now)
        if path == "/start":
            # 기억해 둔 것이 있는지. 모두 이미 열려 있는 것과 처음인 것을 가른다.
            env = environment.build(self.store, key, now, self.cfg.interval_sec)
            known = launcher.targets(self.store, self.cfg, env)
            number = launcher.launch(self.store, self.cfg, key, now, windows, self.opener,
                                     playing=self._playing())
            self._notice = self._opened(todo.title, number, known)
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

    def _opened(self, title, number, known) -> str:
        ours = [i for i in self.store.launch_items(number) if i["set"] == "ours"]
        kinds = [i["kind"] for i in ours if i["result"] == "ok"]
        counts = (("파일", kinds.count("file")), ("프로그램", kinds.count("program")),
                  ("페이지", kinds.count("web") + kinds.count("url")))
        opened = ", ".join(f"{name} {n}개" for name, n in counts if n)
        failed = len(ours) - len(kinds)
        if opened:
            text = f"{title} 시작! {opened}를 열었어요"
        elif failed:
            text = f"{title} 시작!"
        elif known:
            text = f"{title} 시작! 필요한 건 이미 열려 있어요"
        else:
            text = _FIRST_TIME
        if failed:
            text += (f". {failed}개는 열지 못했어요 (파일이 옮겨졌거나 연결 프로그램이 "
                     "없을 수 있어요)")
        if control.is_paused(self.store):
            text += ". 기록이 일시정지 중이라 시간은 기록되지 않아요"
        return text

    def _finish(self, path, fields, now):
        with self.store.locked():
            key = session.current(self.store)
            if key is None or fields.get("key") != key:
                return self._reply(409, "그 일은 지금 하는 일이 아니에요. 새로고침해 주세요.")
            session.stop(self.store, now, self.cfg.interval_sec)
        control.set_hand_study(self.store, False)

    def _study_off(self, path, fields, now):
        control.set_hand_study(self.store, False)

    def _playing(self):
        return self.playing() if self.playing else ()

    def _react(self, path, fields, now):
        button, number = fields.get("button", ""), _number(fields.get("id"))
        windows, playing = (), ()
        if button == "start":
            self._resolve_urls()
            windows, playing = self.list_windows(), self._playing()
        if not coach.react(self.store, self.cfg, number, button, now, windows, self.opener,
                           playing=playing, choice=fields.get("choice") or None):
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
        if status >= 400:
            text = self._document(f'<p>{html.escape(text)}</p><a href="/">새로고침</a>')
        return status, dict(_HEADERS), text.encode("utf-8")

    def _document(self, body):
        return ('<!doctype html><html lang="ko"><meta charset="utf-8">'
                f"<title>{PAGE_TITLE}</title><h1>{PAGE_TITLE}</h1>{body}</html>")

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

    def _line(self, todo, current, spent):
        text = html.escape(todo.title)
        if todo.kind == todos.TEMP:
            text += " [임시]"
        if todo.course:
            text += f" ({html.escape(todo.course)})"
        if todo.due:
            text += f" · {todo.due:%m-%d %H:%M}"
        if todo.key == current:
            text = f"<mark><strong>▶ {text}</strong></mark>"
        if spent:
            _, week, total = spent
            text += (f" <small>이번 주 {totals.duration(week)} · "
                     f"총 {totals.duration(total)}</small>")
        return f"<li>{text}{self._form('/start', '시작', key=todo.key)}</li>"

    def _now(self, items, current, spent):
        """맨 위: 알림 문구, 지금 하는 일, 공부 모드."""
        notice, self._notice = self._notice, ""
        parts = [f"<p><strong>{html.escape(notice)}</strong></p>"] if notice else []
        todo = next((t for t in items if t.key == current), None)
        if todo:
            since = from_text(self.store.get_state("session_since"))
            seconds = max(0, int((self.clock.now() - since).total_seconds()))
            today, week, total = map(totals.duration, spent.get(current, totals.NONE))
            auto = "<br>자동으로 시작됨" if session.is_auto(self.store) else ""
            parts.append(
                f"<p>지금 하는 일: {html.escape(todo.title)} · "
                f'<span id="min" data-sec="{seconds}">{seconds // 60}</span>분째'
                f" · 오늘 {today} · 이번 주 {week} · 총 {total}{auto}</p>"
                f"{self._form('/finish', '끝내기', key=todo.key)}<script>{_SCRIPT}</script>")
        if control.is_hand_study(self.store):
            parts.append(f"<p>공부 모드 켜짐</p>{self._form('/study_off', '끄기')}")
        return "".join(parts)

    def _page(self):
        items, current = self._todos(), session.current(self.store)
        spent = totals.by_task(self.store, self.cfg, self.clock.now())
        lines = "".join(self._line(t, current, spent.get(t.key)) for t in items)
        return self._document(
            f"{self._now(items, current, spent)}"
            f"{self._suggestions()}{self._offers()}<ul>{lines}</ul>{self._add_forms()}"
            f"{self._routines()}{self._levels()}"
            '<p><a href="/decisions">결정 기록</a> · <a href="/label">정답 붙이기</a></p>')

    def _decisions(self):
        """최근 결정, 개입 검토, LLM 에 넣은 것과 받은 것."""
        def table(title, heads, rows):
            def cells(tag, values):
                return "".join(f"<{tag}>{html.escape('' if v is None else str(v))}</{tag}>"
                               for v in values)
            body = "".join(f"<tr>{cells('td', row)}</tr>" for row in rows)
            return f"<h2>{title}</h2><table border=1><tr>{cells('th', heads)}</tr>{body}</table>"

        send = {None: "-", 0: "보류", 1: "보냄"}
        return self._document(
            '<p><a href="/">할 일</a></p>'
            + table("결정", ("시각", "관찰", "행동", "이유"),
                    [(d["ts"], d["observed"], d["action"], d["reason"])
                     for d in self.store.decisions()])
            + table("개입 검토", ("시각", "종류", "규칙 결정", "LLM 결정", "이유", "문장"),
                    [(r["ts"], r["kind"], r["rule_action"], send[r["llm_send"]], r["reason"],
                      r["message"]) for r in self.store.reviews()[::-1][:50]])
            + table("LLM 호출", ("시각", "용도", "모델", "보낸 것", "받은 것", "이유", "결과"),
                    [(c["ts"], c["purpose"], c["model"], c["sent"], c["received"], c["reason"],
                      c["outcome"]) for c in self.store.llm_calls()]))

    def _label_sample(self, path, fields, now):
        if not labels.make_sample(self.store, self.cfg, now):
            return self._reply(409, f"아직 {labels.SIZE}개를 뽑을 만큼 기록이 없어요.")

    def _label(self, path, fields, now):
        ts, choice = fields.get("ts", ""), fields.get("choice", "")
        if not labels.answer(self.store, self.cfg, ts, choice, now):
            return self._reply(400, "고를 수 없는 답")

    def _label_page(self):
        """하나씩 보여준다. 시스템의 분류는 보이지 않는다."""
        items = labels.items(self.store)
        home = '<p><a href="/">할 일</a></p>'
        if not items:
            return self._document(
                f"{home}<p>기록에서 {labels.SIZE}개를 뽑아 정답을 붙입니다.</p>"
                f"{self._form('/label/sample', '표본 만들기')}")
        done = [i for i in items if i["category"] not in (None, labels.SKIP)]
        todo = next((i for i in items if i["category"] is None), None)
        previous = None
        for item in items:
            if item is todo:
                break
            previous = item
        body = f"{home}<p>{len(done)} / {labels.SIZE}</p>"
        body += self._label_item(todo) if todo else "<p>모두 붙였어요.</p>"
        if previous:
            body += f"<h2>직전 답 고치기</h2>{self._label_item(previous)}"
        return self._document(body)

    def _label_item(self, item):
        ts = from_text(item["ts"])
        span = timedelta(minutes=2)
        records = self.store.records_between(ts - span, ts + span)

        def hidden(record):
            return any(has_excluded_word(t, self.cfg.exclude_words)
                       for t in (record.app, record.title))

        def line(record):
            text = f"{record.ts:%H:%M:%S} {record.app} · {record.title or ''}"
            sound = ", ".join(a.app for a in record.audio)
            return html.escape(text + (f" (소리: {sound})" if sound else ""))

        around, last = [], None
        for record in records:
            key = (record.app, record.title, record.audio)
            if key != last and not hidden(record) and not any(
                    has_excluded_word(a.app, self.cfg.exclude_words) for a in record.audio):
                around.append(f"<li>{line(record)}</li>")
            last = key
        now = next((r for r in records if to_text(r.ts) == item["ts"]), None)
        front = line(now) if now and not hidden(now) else "(볼 수 없음: 모르겠음을 고르세요)"
        choices = [(t.key, t.title) for t in labels.todos_at(self.store, ts)]
        choices += [("study", "공부"), ("rest", "휴식"), ("away", "자리 비움"),
                    (labels.SKIP, "모르겠음")]
        buttons = "".join(self._form("/label", html.escape(name), ts=item["ts"], choice=value)
                          for value, name in choices)
        return (f"<p><strong>{ts:%m-%d} {front}</strong></p>"
                f"<ul>{''.join(around)}</ul>{buttons}")

    def _suggestions(self):
        parts = []
        for row in coach.open_suggestions(self.store, self.clock.now()):
            if row["kind"] == "classify":
                parts.append(self._question(row))
                continue
            buttons = "".join(self._form("/react", label, id=row["id"], button=name)
                              for name, label in _BUTTONS)
            parts.append(f"<p>{html.escape(row['message'])}</p>{buttons}")
        return "".join(parts)

    def _question(self, row):
        """되묻기: 정리한 제목과 맞다 / 아니다 / 다른 할 일."""
        app, title = json.loads(row["target"])[:2]
        buttons = "".join(self._form("/react", label, id=row["id"], button=name)
                          for name, label in _ASK_BUTTONS)
        choices = [("study", "공부"), ("rest", "휴식")]
        choices += [(t.key, t.title) for t in judge.open_todos(self.store, self.clock.now())]
        options = "".join(f'<option value="{html.escape(value)}">{html.escape(label)}</option>'
                          for value, label in choices)
        other = self._form("/react", "다른 할 일", f'<select name="choice">{options}</select> ',
                           id=row["id"], button="other")
        return (f"<p>{html.escape(row['message'])}<br>{html.escape(app)} · "
                f"{html.escape(title)}</p>{buttons}{other}")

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
