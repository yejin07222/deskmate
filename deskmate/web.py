"""DeskMate 창의 화면과 버튼 (요구사항 13, 21, 39, DESIGN.md). 127.0.0.1 에만 연다."""
import hashlib
import html
import json
import os
import re
import secrets
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

from . import (__version__, coach, control, decide, env_remove, environment, estimate, goal, history, images, judge, labels,
               launcher, mini, page, plan, resume, routine, session, similar, study_off,
               todos, totals, tray, views, weekly)
from .config import CONFIG_PATH, PROJECT_ROOT, WEEKDAYS
from .models import OWN
from .privacy import has_excluded_word
from .store import from_text, observed, to_text

_TABS = {"todos": "할 일", "calendar": "캘린더", "screentime": "스크린타임"}
PAGE_TITLE = "DeskMate"
# 과목 이름에서 화면에만 떼는 것: 앞의 "학기코드 (캠퍼스)", "(영강)", 영어 이름 괄호, "-00분반"
_TERM = re.compile(r"^\s*\d{3}[A-Z]\s*(\([^)]*\))?")
_SECTION = re.compile(r"\s*-\s*\d+\s*분반\s*$")
# 괄호(전각 포함, 한 겹 안쪽까지) 하나. 안을 보고 뗄지는 _drop_english 가 정한다.
_PAREN = re.compile(r"\s*[(（]((?:[^()（）]|[(（][^()（）]*[)）])*)[)）]")
_HANGUL = re.compile(r"[ᄀ-ᇿ㄰-㆏가-힣一-鿿]")
MAX_BODY = 4096
_UPLOADS = ("/icon", "/appicon", "/miniicon")
_MAX_UPLOAD_BODY = images.MAX_FILE + 65536
QUICK_TITLE = "그냥 공부"
_BUTTONS = (("start", "지금 시작"), ("later", "30분 뒤에"), ("rest", "지금은 쉴래"),
            ("study", "이건 공부 중이야"), ("stop", "오늘은 그만"))
_ASK_BUTTONS = (("yes", "맞다"), ("no", "아니다"))
_LEVELS = dict(zip(decide.LEVELS, ("조용히", "보통", "빡빡하게")))
_FIRST_TIME = "열 창 없음 · 이번부터 기억"
_GROUPS = (("today", "오늘"), ("week", "이번 주"), ("long", "길게 하는 일"))
_UNITS = {"daily": "매일", "weekdays": "평일"}
_HEADERS = {
    "Content-Type": "text/html; charset=utf-8",
    "Cache-Control": "no-store",
    # 다른 페이지가 틀에 넣고 버튼을 누르게 하지 못하게 한다.
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": page.POLICY,
}
_FONT = PROJECT_ROOT / "assets" / "fonts" / "neodgm.woff2"
_FONT_LICENSE = PROJECT_ROOT / "assets" / "fonts" / "LICENSE.txt"
_FAVICON = PROJECT_ROOT / "assets" / "icons" / "tray_rec.ico"


def _drop_english(match) -> str:
    """한글 없이 영문자가 있는 괄호는 뗀다. 로마 숫자만 든 것은 남긴다."""
    inside = match[1]
    english = (re.search("[A-Za-z]", inside) and not _HANGUL.search(inside)
               and not re.fullmatch("[IVX]+", inside.strip()))
    return "" if english else match[0]


def body_limit(path) -> int:
    return _MAX_UPLOAD_BODY if path in _UPLOADS else MAX_BODY


def _multipart(content_type, body) -> dict:
    """{이름: 글자}. "file" 만 바이트 그대로."""
    boundary = content_type.partition("boundary=")[2].strip('"').encode()
    fields = {}
    for part in body.split(b"--" + boundary) if boundary else ():
        head, found, value = part.partition(b"\r\n\r\n")
        name = re.search(rb'; name="([^"]*)"', head)
        if found and name:
            name, value = name[1].decode("ascii", "replace"), value.removesuffix(b"\r\n")
            fields[name] = value if name == "file" else value.decode("utf-8", "replace")
    return fields


def short_course(name: str) -> str:
    """화면에 보일 짧은 과목 이름. 다 떼어 남는 게 없으면 그대로."""
    short = _SECTION.sub("", _TERM.sub("", name)).replace("(영강)", "")
    return _PAREN.sub(_drop_english, short).strip() or name


class App:
    def __init__(self, store, cfg, clock, opener, list_windows, resolve=None, playing=None,
                 llm_on=None, config_path=CONFIG_PATH, pick=None, guess=None):
        self.guess = guess  # () -> [(경로, 수정 시각)]. 배운 창이 없는 일의 추정에 쓴다
        self.pick = pick  # () -> 고른 그림 파일 내용 | None(닫음). DeskMate 가 띄우는 열기 창
        self.llm_on = llm_on  # 로컬 AI 를 쓸 수 있는지. 모르면 None
        self.config_path = config_path  # 열기만 하고 읽지 않는다
        self.resolve = resolve  # 열기 전에 주소를 찾는다
        self.playing = playing  # () -> 재생 중인 MediaSession
        self.store = store
        self.cfg = cfg
        self.clock = clock
        self.opener = opener
        self.list_windows = list_windows
        self.token = secrets.token_urlsafe(32)
        self._notice = ""  # 다음 화면에 한 번만 보일 문구
        self._editing = ""  # 다음 화면에서 편집 칸을 열어 둘 할 일 key

    def handle(self, method, path, headers, body) -> tuple[int, dict, bytes]:
        self._shown = None  # 칩에 쓰는 열린 창. 요청마다 한 번만 읽는다
        port = self.cfg.web_port
        # 다른 이름으로 들어온 요청(DNS 바꿔치기)은 거절한다.
        if headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return 403, dict(_HEADERS), "거절".encode()
        pages = {"/": self._page, "/decisions": self._decisions, "/label": self._label_page,
                 "/settings": self._settings, "/wipe": self._wipe_page,
                 "/help/hotkeys": self._help_hotkeys, "/help/records": self._help_records,
                 "/help/about": self._help_about, "/calendar": self._calendar,
                 "/screentime": self._screentime,
                 "/screentime/week": lambda: self._screentime(week=True)}
        if method == "GET" and path.startswith("/calendar/"):
            text = path.removeprefix("/calendar/")
            month, day = views.parse_month(text), views.parse_day(text)
            if month:
                return self._reply(200, self._calendar(*month))
            if day:
                return self._reply(200, self._calendar(day.year, day.month, day))
        if method == "GET" and path.startswith("/label?"):
            back = parse_qs(urlsplit(path).query).get("back", [""])[0]
            return self._reply(200, self._label_page(max(0, _number(back))))
        if method == "GET" and path in pages:
            return self._reply(200, pages[path]())
        if method == "GET" and path == "/state":
            return 200, {**_HEADERS, "Content-Type": "text/plain"}, self._state().encode()
        if method == "GET" and (path == "/favicon.ico" or path.startswith("/app-icon/")):
            icon = self._app_icon() or _FAVICON
            return 200, {**_HEADERS, "Content-Type": "image/x-icon"}, icon.read_bytes()
        if method == "GET" and path == "/font":
            return 200, {**_HEADERS, "Content-Type": "font/woff2"}, _FONT.read_bytes()
        if method == "GET" and path.partition("?")[0] in ("/preview/tray", "/preview/mini"):
            return self._preview(path.partition("?")[0].removeprefix("/preview/"))
        if method == "GET" and path.startswith("/icon/"):
            return self._icon(path.removeprefix("/icon/").partition("?")[0])
        posts = {"/appicon": self._set_app_icon, "/appicon/reset": self._reset_app_icon,
                 "/miniicon": self._set_mini_icon, "/miniicon/reset": self._reset_mini_icon,
                 "/appicon/pick": self._pick, "/miniicon/pick": self._pick, "/icon/pick": self._pick,
                 "/view": self._view, "/icon": self._set_icon, "/icon/reset": self._reset_icon,
                 "/start": self._open, "/resume": self._open, "/react": self._react,
                 "/level": self._level, "/routine": self._routine, "/routine/mode": self._routine_mode,
                 "/add": self._add, "/quick": self._quick,
                 "/finish": self._finish, "/study_off": self._study_off, "/study_on": self._study_on,
                 "/label": self._label, "/label/sample": self._label_sample,
                 "/done": self._done, "/undo": self._done, "/pause": self._pause,
                 "/config": self._config, "/wipe": self._wipe,
                 "/env/remove": self._env_remove, "/env/restore": self._env_restore,
                 "/fold": self._fold, "/rename": self._rename, "/delete": self._delete, "/goal": self._set_goal, "/theme": self._set_theme, "/routine/start": self._routine_start,
                 "/tab": self._tab, "/plan": self._plan_reply,
                 "/weekly": self._weekly_close,
                 "/mini/top": self._mini_top, "/cancel": self._cancel, "/calendar/done": self._calendar_done, "/plan/edit": self._plan_edit}
        if method != "POST" or path not in posts:
            return self._reply(404, "없음")

        content_type = headers.get("Content-Type") or ""
        if path in _UPLOADS and content_type.startswith("multipart/form-data"):
            fields = _multipart(content_type, body)
        else:
            form = parse_qs(body.decode("utf-8", "replace"))
            fields = {name: values[0] for name, values in form.items()}
        token = fields.get("token", "")
        if not secrets.compare_digest(token.encode(), self.token.encode()):
            return self._reply(403, "오래된 페이지라 아무것도 하지 않았어요. DeskMate가 다시 "
                                    "시작되면 전에 열어 둔 페이지의 버튼은 동작하지 않아요. "
                                    "새로고침한 뒤 다시 눌러 주세요.")
        if len(fields.get("file", b"")) > images.MAX_FILE:
            return self._reply(413, "5MB가 넘는 파일은 받지 않아요.")
        try:
            refused = posts[path](path, fields, self.clock.now())
            if not refused and path in ("/rename", "/goal", "/env/remove", "/env/restore",
                                    "/icon", "/icon/pick", "/icon/reset", "/routine/mode"):
                self._editing = fields.get("key", "")
        except Exception as e:  # 문구에는 경로나 제목이 섞일 수 있어 종류만 남긴다
            self.store.add_event(self.clock.now(), "web_error", type(e).__name__)
            return self._reply(500, f"처리하지 못했어요 (오류: {type(e).__name__})")
        back = "/label" if path.startswith("/label") else "/"
        if path in ("/pause", "/config", "/theme", "/view", "/mini/top", "/appicon", "/appicon/reset",
                    "/appicon/pick", "/miniicon", "/miniicon/reset", "/miniicon/pick") or fields.get("back") == "settings":
            back = "/settings"
        where = fields.get("back", "")
        shown = where.removeprefix("calendar/")
        if where.startswith("calendar/") and (views.parse_month(shown) or views.parse_day(shown)):
            back = f"/{where}"
        return refused or (303, {**_HEADERS, "Location": back}, b"")

    def _open(self, path, fields, now):
        # 요청에서는 할 일 key 만 받는다. 열 대상은 저장된 기록에서 정한다.
        key = fields.get("key", "")
        todo = next((t for t in self._todos() if t.key == key), None)
        if todo is None:
            return self._reply(404, "목록에 없는 할 일이에요. 끝났거나 지워졌을 수 있어요.")
        self._resolve_urls()
        if path == "/start":
            question = self._similar(todo, fields, now)
            if question:
                return question
        windows = self.list_windows()
        coach.accept_by_start(self.store, key, now)
        if path == "/start":
            # 기억해 둔 것이 있는지. 모두 이미 열려 있는 것과 처음인 것을 가른다.
            env, _ = self._env(key)
            env_remove.update(self.store, key, now)
            known = launcher.targets(self.store, self.cfg, env, key)
            number = launcher.launch(self.store, self.cfg, key, now, windows, self.opener,
                                     playing=self._playing(),
                                     guess=lambda env: self._fill(key, env))
            self._notice = self._opened(todo.title, number, known) + self._open_names(
                key, number, known)
        else:  # 이어하기는 브라우저가 닫힌 경우에만 주소를 연다
            resume.accept(self.store, self.cfg, key, now, windows, self.opener)

    def _similar(self, todo, fields, now):
        """비슷한 이름의 창을 물려받을지 묻는 화면. 물을 것이 없으면 None."""
        asked = self.store.similar_ask(todo.key)
        if asked and asked["answer"] is not None:
            return None
        if asked and fields.get("similar") in ("yes", "no"):
            self.store.answer_similar(todo.key, fields["similar"] == "yes", now)
            return None
        found = similar.find(self.store, todo, now, self.cfg.interval_sec)
        if found is None:
            return None
        other, items = found
        self.store.ask_similar(todo.key, other.key, items, now)
        more = {"key": todo.key, "back": fields.get("back", "")}
        return self._reply(200, self._sub_page("같은 창으로 열까요?", (
            f"<p>{html.escape(todo.title)}은(는) {html.escape(other.title)}와(과) 비슷해 보여요. "
            "같은 창으로 열까요?</p>"
            + self._form("/start", "맞아", style="go", similar="yes", **more)
            + self._form("/start", "아니야", similar="no", **more)), back="/"))

    def _add(self, path, fields, now):
        course = fields.get("course") or None
        if course is not None and course not in self.store.course_names():
            return self._reply(400, "없는 과목")
        date, time = fields.get("date", ""), fields.get("time", "")
        if time and not date:
            return self._reply(400, "시간만으로는 마감을 정할 수 없음")
        due = f"{date}T{time}" if time else date or None
        try:
            minutes = goal.parse_minutes(fields.get("goal", ""))
        except ValueError:
            return self._reply(400, "목표 시간이 잘못됨")
        try:
            key = todos.add(self.store, fields.get("title", ""), due=due, course=course)
            self.store.set_goal(key, minutes)
        except todos.TodoError:
            return self._reply(400, "제목이나 마감 형식이 잘못됨")

    def _quick(self, path, fields, now):
        title = fields.get("title", "").strip() or QUICK_TITLE
        with self.store.locked():  # 만들고 시작하기 전의 임시 할 일은 끝난 것으로 보인다
            session.start(self.store, todos.add(self.store, title, kind=todos.TEMP), now)
        if fields.get("study") == "1":
            control.set_hand_study(self.store, True)

    def _open_names(self, key, number, known) -> str:
        """기억해 둔 것 중 이미 열려 있어 다시 열지 않은 것."""
        there = {(i["kind"], i["item"]) for i in self.store.launch_items(number)
                 if i["set"] == "already_open"}
        titles = {history.canonical(r["url"]): r["title"]
                  for r in self.store.web_tabs(key) if r["url"]}
        names = [self._item_name(*item, titles) for item, _ in known if item in there]
        names = ", ".join(name for name in names if name)
        return f" · 열려 있음: {names}" if names else ""

    def _opened(self, title, number, known) -> str:
        ours = [i for i in self.store.launch_items(number) if i["set"] == "ours"]
        kinds = [i["kind"] for i in ours if i["result"] == "ok"]
        counts = (("파일", kinds.count("file")), ("프로그램", kinds.count("program")),
                  ("페이지", kinds.count("web") + kinds.count("url")))
        opened = ", ".join(f"{name} {n}개" for name, n in counts if n)
        failed = len(ours) - len(kinds)
        guessed = self.store.guessed(number)
        if guessed:
            text = f"{title} 시작, 추정으로 {len(guessed)}개 열음"
        elif opened:
            text = f"{title} 시작 · 열음: {opened}"
        elif failed:
            text = f"{title} 시작"
        elif known:
            text = f"{title} 시작 · 이미 열려 있음"
        else:
            text = _FIRST_TIME
        if failed:
            text += f" · 못 연 것 {failed}개"
        if control.is_paused(self.store):
            text += " · 일시정지 중, 시간 기록 안 함"
        return text

    def _cancel(self, path, fields, now):
        key = session.current(self.store)
        if key is None or fields.get("key") != key or not session.cancel(
                self.store, now, self.cfg.interval_sec):
            return self._reply(409, "취소할 수 없어요. 시작한 지 5분이 지났거나 이미 끝났어요.")
        control.set_hand_study(self.store, False)

    def _finish(self, path, fields, now):
        with self.store.locked():
            key = session.current(self.store)
            if key is None or fields.get("key") != key:
                return self._reply(409, "그 일은 지금 하는 일이 아니에요. 새로고침해 주세요.")
            session.stop(self.store, now, self.cfg.interval_sec)
        control.set_hand_study(self.store, False)
        self.store.set_state("finished_ts", to_text(now))  # 제안을 건넬 틈

    def _study_off(self, path, fields, now):
        control.set_hand_study(self.store, False)

    def _study_on(self, path, fields, now):
        study_off.restore(self.store, now)

    def _study_notice(self):
        if not study_off.notice(self.store, self.clock.now()):
            return ""
        why = self._why(self.store.find_decision("study_off", study_off.OBSERVED))
        return f'<p>공부 모드 껐음</p>{self._form("/study_on", "다시 켜기")}{why}'

    def _playing(self):
        return self.playing() if self.playing else ()

    def _react(self, path, fields, now):
        button, number = fields.get("button", ""), _number(fields.get("id"))
        windows, playing = (), ()
        if button == "start":
            self._resolve_urls()
            windows, playing = self.list_windows(), self._playing()
        if not coach.react(self.store, self.cfg, number, button, now, windows, self.opener,
                           playing=playing, choice=fields.get("choice") or None,
                           guess=self._fill):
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

    def _routine_mode(self, path, fields, now):
        number, mode = _number(fields.get("id")), fields.get("mode", "")
        if mode not in ("ask", "auto"):
            return self._reply(400, "알 수 없는 방식")
        if not any(r["id"] == number and r["answer"] == 1 and r["active"]
                   for r in self.store.routines()):
            return self._reply(404, "확인한 반복 일이 아니에요.")
        self.store.set_routine_auto(number, mode == "auto")

    def _mode_buttons(self, row, **extra) -> str:
        auto = row["id"] in self.store.routine_auto()
        return "".join(
            self._form("/routine/mode", ("✓ " if on == auto else "") + label, id=row["id"],
                       mode=mode, **extra)
            for mode, on, label in (("ask", False, "시간 되면 물어보기"),
                                    ("auto", True, "자동으로 켜기")))

    def _routine_panel(self, key, summary, rows) -> str:
        """반복 일 줄의 편집 칸."""
        opened = ""
        if key == self._editing:
            opened, self._editing = " open", ""
        buttons = "".join(self._mode_buttons(row, key=key) for row in rows)
        return (f'<details class="edit"{opened}><summary>{summary}</summary>'
                f'<div class="panel">{buttons}<a class="close" href="/">닫기</a></div></details>')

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

    def _calendar(self, year=None, month=None, selected=None):
        now = self.clock.now()
        year, month = (year, month) if year else (now.year, now.month)
        if selected is None:  # 처음엔 오늘, 다른 달이면 1일
            selected = now.date() if (year, month) == (now.year, now.month) else date(year, month, 1)
        show_done = self.store.get_setting("cal_done", "1") != "0"
        back = f"calendar/{selected}"

        def row(todo, day):
            finished = todo.done or todo.submitted
            days = (todo.due.date() - now.date()).days
            left = "D-day" if days == 0 else f"D-{days}" if days > 0 else f"D+{-days}"
            urgent = ' class="urgent"' if not finished and todo.due - now < timedelta(days=1) else ""
            notes = [f"<span{urgent}>{left}</span>"]
            if todo.course:
                notes.append(html.escape(short_course(todo.course)))
            button = "" if finished else self._form("/start", "시작", style="go", key=todo.key,
                                                   back=back)
            return (f'<li class="todo{" done" if finished else ""}"><div class="info">'
                    f'<span class="title">{html.escape(todo.title)}</span>'
                    f'<span class="note">{" · ".join(notes)}</span></div>{button}</li>')

        def done_form(on):
            return self._switch("/calendar/done", "완료 보기", on, back=back)

        return self._document(views.month_page(self.store, self.cfg, now, year, month, selected,
                                               show_done, row, done_form)
                              + self._footer("calendar"))

    def _calendar_done(self, path, fields, now):
        if fields.get("on") not in ("0", "1"):
            return self._reply(400, "켜기 또는 끄기만 받아요")
        self.store.set_setting("cal_done", fields["on"])

    def _screentime(self, week=False):
        return self._document(views.screen_page(self.store, self.cfg, self.clock.now(), week)
                              + self._footer("screentime"))

    def _app_icon(self):
        return tray.Controls(self.store, self.clock, None).icon_file()

    def _favicon_url(self) -> str:
        """사용자 아이콘은 상태나 사진이 바뀌면 주소가 바뀌어야 브라우저가 새로 읽는다."""
        path = self._app_icon()
        return f"/app-icon/{path.stem}-{path.stat().st_mtime_ns}.ico" if path else "/favicon.ico"

    def _preview(self, which):
        """설정 화면의 아이콘 미리보기: 지금 트레이 아이콘, 지금 미니 아이콘."""
        file = (self._app_icon() or _FAVICON) if which == "tray" else mini.icon_path(self.store)
        kind = "image/x-icon" if file.suffix == ".ico" else "image/png"
        return 200, {**_HEADERS, "Content-Type": kind}, file.read_bytes()

    def _preview_url(self, which) -> str:
        """그림이 바뀌면 주소도 바뀌게 한다."""
        file = (self._app_icon() or _FAVICON) if which == "tray" else mini.icon_path(self.store)
        return f"/preview/{which}?v={file.stat().st_mtime_ns}"

    def _set_app_icon(self, path, fields, now):
        try:
            images.save_app(self.store.icons_dir, fields.get("file", b""))
        except ValueError:
            return self._reply(400, "png나 jpg 그림만 받아요.")

    def _set_mini_icon(self, path, fields, now):
        try:
            images.save_mini(self.store.icons_dir, fields.get("file", b""))
        except ValueError:
            return self._reply(400, "png나 jpg 그림만 받아요.")

    def _pick(self, path, fields, now):
        """[바꾸기]: DeskMate 가 열기 창을 띄워 고른 그림을 올리기와 같은 방법으로 저장한다.

        Edge 는 400보다 좁은 창에서 파일 칸의 창을 막아서, 화면에는 파일 칸을 두지 않는다.
        """
        if path == "/icon/pick" and not self._known(fields.get("key", "")):
            return self._reply(404, "목록에 없는 할 일이에요.")
        if self.pick is None:
            return self._reply(503, "파일 고르는 창을 열 수 없어요.")
        data = self.pick()
        if data is None:
            return None  # 창을 닫음: 바꾸지 않는다
        if len(data) > images.MAX_FILE:
            return self._reply(413, "5MB가 넘는 파일은 받지 않아요.")
        save = {"/appicon/pick": self._set_app_icon, "/miniicon/pick": self._set_mini_icon,
                "/icon/pick": self._set_icon}[path]
        return save(path, {**fields, "file": data}, now)

    def _reset_mini_icon(self, path, fields, now):
        images.remove_mini(self.store.icons_dir)

    def _reset_app_icon(self, path, fields, now):
        images.remove_app(self.store.icons_dir)

    def _view(self, path, fields, now):
        name = fields.get("view", "")
        if name not in ("list", "icon"):
            return self._reply(400, "없는 보기 방식")
        self.store.set_setting("view", name)

    def _icons(self) -> bool:
        return self.store.get_setting("view") == "icon"

    def _icon(self, key):
        if not todos.KEY.fullmatch(key):
            return self._reply(404, "없음")
        path = images.todo_path(self.store.icons_dir, key)
        data = path.read_bytes() if path.is_file() else images.default_png()
        return 200, {**_HEADERS, "Content-Type": "image/png"}, data

    def _icon_url(self, key) -> str:
        """그림이 바뀌면 주소도 바뀌게 한다."""
        path = images.todo_path(self.store.icons_dir, key)
        return f"/icon/{key}?v={path.stat().st_mtime_ns if path.is_file() else 0}"

    def _known(self, key) -> bool:
        return any(t.key == key for t in sum(self._listed(), []))

    def _set_icon(self, path, fields, now):
        key = fields.get("key", "")
        if not self._known(key):
            return self._reply(404, "목록에 없는 할 일이에요.")
        try:
            images.save_todo(self.store.icons_dir, key, fields.get("file", b""),
                             fields.get("original") == "1")
        except ValueError:
            return self._reply(400, "png나 jpg 그림만 받아요.")

    def _reset_icon(self, path, fields, now):
        key = fields.get("key", "")
        if not self._known(key):
            return self._reply(404, "목록에 없는 할 일이에요.")
        images.remove_todo(self.store.icons_dir, key)

    def _icon_forms(self, key) -> str:
        original = '<label><input type="checkbox" name="original" value="1"> 원본 그대로</label>'
        return (self._form("/icon/pick", "아이콘 바꾸기", inputs=original, key=key)
                + self._form("/icon/reset", "기본으로 되돌리기", key=key))

    def _cell(self, todo, current, resuming):
        """아이콘 보기의 칸. 누르면 목록의 버튼과 같다."""
        status = "끝남" if todo.done else "하는 중" if todo.key == current else ""
        if not status and todo.due:
            days = (todo.due.date() - self.clock.now().date()).days
            status = "D-day" if days == 0 else f"D-{days}" if days > 0 else f"D+{-days}"
        face = (f'<img src="{self._icon_url(todo.key)}" alt="" width="48" height="48">'
                f'<span class="name">{html.escape(todo.title)}</span>'
                f'<span class="note">{status}</span>')
        if not todo.done:
            face = self._form("/resume" if todo.key == resuming else "/start", face,
                              style="icon", key=todo.key)
        opened = ""
        if todo.key == self._editing:
            opened, self._editing = " open", ""
        classes = "cell" + (" current" if todo.key == current else "") + (
            " done" if todo.done else "")
        return (f'<li class="{classes}">{face}<details class="edit"{opened}>'
                f'<summary aria-label="편집">⋯</summary>{self._edit_panel(todo)}</details></li>')

    def _tab(self, path, fields, now):
        name = fields.get("tab", "")
        if name not in _TABS:
            return self._reply(400, "없는 탭")
        self.store.set_setting("tab", name)

    def _selected_tab(self) -> str:
        name = self.store.get_setting("tab")
        return name if name in _TABS else "todos"

    def _footer(self, selected) -> str:
        """맨 아래 줄: 탭과 관리 정도."""
        tabs = "".join(self._form("/tab", label, style="tab on" if name == selected else "tab",
                                  tab=name) for name, label in _TABS.items())
        return f'<footer><span class="tabs">{tabs}</span>{self._levels()}</footer>'

    def _document(self, body, state=""):
        data = f' data-theme="{self._theme()}"' + (f' data-state="{state}"' if state else "")
        return ('<!doctype html><html lang="ko"><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width">'
                f'<title>{PAGE_TITLE}</title><link rel="icon" href="{self._favicon_url()}">'
                f"<style>{page.STYLE}</style><body{data}>"
                f'<header><h1>{PAGE_TITLE}</h1><a href="/settings" aria-label="설정">⚙</a></header>'
                f"{body}<script>{page.SCRIPT}</script></body></html>")

    def _theme(self) -> str:
        name = self.store.get_setting("theme")
        return name if name in page.THEMES else "mint"

    def _set_theme(self, path, fields, now):
        name = fields.get("name", "")
        if name not in page.THEMES:
            return self._reply(400, "없는 테마")
        self.store.set_setting("theme", name)

    def _switch(self, path, name, on, invert=False, **more) -> str:
        """켜기/끄기: 이름과 스위치가 한 버튼이라 어디를 눌러도 바뀐다. 누르면 반대 값(on)을 보낸다.

        invert: 보내는 on 이 스위치와 같은 뜻이 아닐 때(일시정지: 켜짐=기록 중, on=1 이 일시정지).
        """
        hidden = "".join(
            f'<input type="hidden" name="{key}" value="{html.escape(str(value))}">'
            for key, value in {"token": self.token, "on": "1" if on == invert else "0", **more}.items())
        return (f'<form method="post" action="{path}">{hidden}'
                f'<button class="switch{" on" if on else ""}" role="switch" '
                f'aria-checked="{"true" if on else "false"}"><span class="name">{name}</span>'
                '<span class="track"><i class="knob"></i></span></button></form>')

    def _form(self, path, label, inputs="", style="", aria="", values=None, **more):
        hidden = "".join(
            f'<input type="hidden" name="{name}" value="{html.escape(str(value))}">'
            for name, value in {"token": self.token, **(values or {}), **more}.items())
        attrs = (f' class="{style}"' if style else "") + (f' aria-label="{aria}"' if aria else "")
        return (f'<form method="post" action="{path}">{hidden}{inputs}'
                f"<button{attrs}>{label}</button></form>")

    def _add_forms(self):
        options = "".join(
            f'<option value="{html.escape(name)}">{html.escape(short_course(name))}</option>'
            for name in self.store.course_names())
        add = ('<label>제목 <input name="title" required maxlength="200"></label>'
               '<label>목표 시간(선택) <input type="number" name="goal" min="0.5" step="0.5"></label>'
               '<label>마감 <input type="date" name="date"></label>'
               '<input type="time" name="time" aria-label="마감 시각">'
               '<label>과목 <select name="course"><option value="">없음</option>'
               f"{options}</select></label>")
        quick = ('<label>제목(비워도 됨) <input name="title" maxlength="200"></label>'
                 '<label><input type="checkbox" name="study" value="1"> 공부 모드도 켜기</label>')
        return ('<nav class="actions">'
                f'<details><summary>+ 추가</summary>{self._form("/add", "추가", add)}</details>'
                "<details><summary>그냥 공부 시작</summary>"
                f'{self._form("/quick", "그냥 공부 시작", quick, style="go")}</details></nav>')

    def _check(self, todo):
        path, mark, aria = (("/undo", "☑", "완료 해제") if todo.done
                            else ("/done", "☐", "완료"))
        return self._form(path, mark, style="check", aria=aria, key=todo.key)

    def _fill(self, key, env) -> tuple:
        """(환경, 추정한 항목). 파일 목록을 받지 않았으면 추정하지 않는다."""
        if self.guess is None:
            return env, set()
        return estimate.fill(self.store, self.cfg, key, env, self.clock.now(), self.guess,
                             short_course)

    def _env(self, key) -> tuple:
        return self._fill(key, environment.build(self.store, key, self.clock.now(),
                                                 self.cfg.interval_sec))

    def _targets(self, key) -> list[tuple]:
        env, _ = self._env(key)
        return [item for item, _ in launcher.targets(self.store, self.cfg, env, key)]

    def _item_name(self, kind, value, titles) -> str | None:
        """칩의 이름. 제외 단어가 든 것은 None (웹은 주소의 호스트만)."""
        if kind == "url":
            name = "LMS 과제"
        elif kind == "web":
            name = titles.get(value) or urlsplit(value).hostname
        else:
            name = value[:-4] if kind == "program" else value
        for text in (name, urlsplit(value).hostname if kind == "web" else None):
            if text and not has_excluded_word(text, self.cfg.exclude_words):
                return text
        return None

    def _chips(self, key):
        """[시작]으로 열릴 것의 이름과 ✕, 방금 뺀 것의 ↺."""
        titles = {history.canonical(r["url"]): r["title"]
                  for r in self.store.web_tabs(key) if r["url"]}
        chips = []
        if self._shown is None:
            windows = self.list_windows()
            self._shown = windows, launcher.open_items(self.cfg, windows), self._playing()
        windows, base, playing = self._shown
        opened = (set(base[0]), *base[1:])
        opened[0].update(launcher.open_web_items(self.store, self.cfg, key, windows, playing))
        guessed = self._env(key)[1]
        for kind, value in self._targets(key):
            name = self._item_name(kind, value, titles)
            if name:
                state = " · 열려 있음" if launcher.is_open((kind, value), opened) else ""
                drop = self._form("/env/remove", "✕", style="x", aria="빼기",
                                  values={"key": key, "kind": kind, "item": value})
                mark = "<small>추정</small>" if (kind, value) in guessed else ""
                chips.append(f'<span class="chip">{html.escape(name)}{mark}{state}{drop}</span>')
        empty = "" if chips else "아직 배운 창 없음"
        gone = env_remove.chips(self.store, key, self.clock.now())
        for kind, value, how in gone:
            name = self._item_name(kind, value, titles)
            if name:
                label = "자동으로 뺐어요 ↺" if how == "auto" else "뺐어요 ↺"
                undo = self._form("/env/restore", label, style="x",
                                  values={"key": key, "kind": kind, "item": value})
                why = (self._why(self.store.find_decision(
                    "auto_remove", observed(todo=key, kind=kind, item=value)))
                    if how == "auto" else "")
                chips.append(f'<span class="chip gone">{html.escape(name)} {undo}{why}</span>')
                empty = ""
        return f'<span class="chips">{"".join(chips) or empty}</span>'

    def _recommended(self, todo, spent) -> tuple[int | None, int]:
        """(오늘 추천 초 | None, 오늘 한 초)."""
        minutes = self.store.goals().get(todo.key)
        today, _, total = spent or totals.NONE
        if minutes is None:
            return None, today
        return goal.recommend(minutes * 60, total - today, todo.due, self.clock.now()), today

    def _goal_note(self, todo, spent) -> str:
        minutes = self.store.goals().get(todo.key)
        if minutes is None or todo.done:
            return ""
        recommended, today = self._recommended(todo, spent)
        if recommended:
            text = f"오늘 {totals.duration(recommended)} 추천 · {totals.duration(today)} 함"
        elif todo.due is None:
            total = (spent or totals.NONE)[2]
            text = f"목표 {totals.duration(minutes * 60)} · 누적 {totals.duration(total)}"
        else:
            return ""
        return f'<span class="note">{text}</span>'

    def _edit_panel(self, todo) -> str:
        """제목을 누르면 열리는 편집 칸."""
        name = (f'<input name="title" value="{html.escape(todo.title)}" required '
                'maxlength="200" aria-label="이름">')
        parts = [self._form("/rename", "이름 바꾸기", name, key=todo.key)]
        if not todo.done:
            minutes = self.store.goals().get(todo.key)
            value = "" if minutes is None else f"{minutes / 60:g}"
            field = ('<label>목표 시간 <input type="number" name="goal" min="0" step="any" '
                     f'value="{value}"></label>')
            parts.append(self._form("/goal", "저장", field, key=todo.key))
            parts.append(f'<p class="sub">시작하면 열리는 창</p>{self._chips(todo.key)}')
        for row in self.store.routines():
            if (row["kind"], row["value"], row["answer"], row["active"]) == (
                    "todo", todo.key, 1, 1):
                when = f"{row['minute'] // 60:02d}:{row['minute'] % 60:02d}"
                parts.append(f'<p class="sub">반복 일 {when}</p>'
                             f"{self._mode_buttons(row, key=todo.key)}")
        parts.append(self._icon_forms(todo.key))
        parts.append(self._form("/delete", "삭제", style="danger", key=todo.key))
        parts.append('<a class="close" href="/">닫기</a>')
        return f'<div class="panel">{"".join(parts)}</div>'

    def _rename(self, path, fields, now):
        key = fields.get("key", "")
        if not any(t.key == key for t in sum(self._listed(), [])):
            return self._reply(404, "목록에 없는 할 일이에요.")
        try:
            todos.rename(self.store, key, fields.get("title", ""))
        except todos.TodoError:
            return self._reply(400, "이름이 비어 있어요")

    def _delete(self, path, fields, now):
        key = fields.get("key", "")
        todo = next((t for t in sum(self._listed(), []) if t.key == key), None)
        if todo is None:
            return self._reply(404, "목록에 없는 할 일이에요.")
        if fields.get("confirm") != "1":
            return self._reply(200, self._sub_page("삭제할까요?", (
                f"<p>{html.escape(todo.title)}</p><p>목록에서 없앱니다. 지난 작업 시간과 분류 "
                "기록은 남아요.</p>"
                + self._form("/delete", "삭제", style="danger", key=key, confirm="1")), back="/"))
        with self.store.locked():
            if session.current(self.store) == key:
                session.stop(self.store, now, self.cfg.interval_sec)
                control.set_hand_study(self.store, False)
            todos.remove(self.store, key)

    def _set_goal(self, path, fields, now):
        key = fields.get("key", "")
        if not any(t.key == key for t in self._todos()):
            return self._reply(404, "목록에 없는 할 일이에요.")
        try:
            minutes = goal.parse_minutes(fields.get("goal", ""))
        except ValueError:
            return self._reply(400, "목표 시간이 잘못됨")
        self.store.set_goal(key, minutes)

    def _line(self, todo, current, spent, resuming):
        if self._icons():
            return self._cell(todo, current, resuming)
        now = self.clock.now()
        notes = []
        urgent = ""
        if todo.due:
            days = (todo.due.date() - now.date()).days
            left = "D-day" if days == 0 else f"D-{days}" if days > 0 else f"D+{-days}"
            if todo.due - now < timedelta(days=1):
                urgent = ' class="urgent"'
            notes.append(f"<span{urgent}>{left}</span>")
        if todo.course:
            notes.append(html.escape(short_course(todo.course)))
        marker = "▶ " if todo.key == current else ""
        tag = " [임시]" if todo.kind == todos.TEMP else ""
        week_total = ""
        if spent and spent[2] >= 60:  # 1분이 안 되면 둘 다 "0분"
            _, week, total = spent
            week_total = (f"<small>이번 주 {totals.duration(week)} · "
                          f"총 {totals.duration(total)}</small>")
        recommended, today_sec = self._recommended(todo, spent)
        met = recommended is not None and today_sec >= recommended and not todo.done
        week_total = self._goal_note(todo, spent) + week_total
        button = ""
        if todo.key == current and not todo.done:  # 하는 중: 누르면 끝내기와 같다
            button = self._form("/finish", "하는 중", style="go on", key=todo.key)
        elif not todo.done:
            path, label = (("/resume", "이어하기") if todo.key == resuming
                           else ("/start", "시작"))
            button = self._form(path, label, style="go", key=todo.key)
        classes = "todo" + (" current" if todo.key == current else "") + (
            " done" if todo.done else "") + (" met" if met else "")
        opened = ""
        if todo.key == self._editing:
            opened, self._editing = " open", ""
        return (f'<li class="{classes}">{self._check(todo)}<div class="info">'
                f'<details class="edit"{opened}><summary>{marker}'
                f'<span class="title">{html.escape(todo.title)}</span>{tag}'
                f'<span class="note">{" · ".join(notes)}</span>{week_total}</summary>'
                f"{self._edit_panel(todo)}</details></div>{button}</li>")

    def _last_activity(self):
        """최근 1분의 마지막 분류. 없으면 None."""
        now = self.clock.now()
        # DeskMate 화면을 보는 동안은 그 직전 상태를 보여준다.
        records = self.store.records_between(now - timedelta(hours=12), now)
        until = now
        while records and records[-1].reason == OWN:
            until = records.pop().ts
        last = self.store.activity_between(until - timedelta(minutes=1), records[-1].ts
                                           ) if records else []
        if not last or last[-1].ts < until - timedelta(minutes=1):
            return None
        return last[-1]

    def _guess(self):
        """자동 분류가 할 일일 때의 (문구, 할 일 | None). 아니면 None."""
        last = None if control.is_paused(self.store) else self._last_activity()
        if last is None or last.category != "task":
            return None
        todo = next((t for t in self._todos() if t.key == last.todo_key), None)
        name = f"{todo.title} 하는" if todo else "할 일"
        return f"{name} 중인 것 같아요", todo

    def _status_text(self) -> str:
        if control.is_paused(self.store):
            return "일시정지 중"
        guess = self._guess()
        if guess:
            return guess[0]
        last = self._last_activity()
        if last is None:
            return "기록 없음"
        return {"rest": "쉬는 중", "away": "자리 비움", "study": "공부 중"}.get(
            last.category, "기록 제외")

    def _timer(self, todo, spent):
        """맨 위 칸: 지금 하는 일, 없으면 공부 시간."""
        if todo:
            since = from_text(self.store.get_state("session_since"))
            seconds = max(0, int((self.clock.now() - since).total_seconds()))
            today, week, total = map(totals.duration, spent.get(todo.key, totals.NONE))
            auto = ""
            if session.is_auto(self.store):
                why = self._why(self.store.find_decision("auto_start", observed(todo=todo.key)))
                auto = f"<p>자동으로 시작됨</p>{why}"
            paused = "<p>일시정지 중</p>" if control.is_paused(self.store) else ""
            clock = f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"
            return (f'<p class="now">{html.escape(todo.title)}</p>{auto}{paused}'
                    f'<p id="timer" data-sec="{seconds}">{clock}</p>'
                    f'<p class="sub">오늘 {today} · 이번 주 {week} · 총 {total}</p>')
        now = self.clock.now()
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        ticks = self.store.study_ticks(today, today - timedelta(days=today.weekday()))
        studied = [f"{n * self.cfg.interval_sec // 3600}:"
                   f"{n * self.cfg.interval_sec // 60 % 60:02d}" for n in ticks]
        sub = f'<p class="sub">오늘 {studied[0]} · 이번 주 {studied[1]}</p>'
        guess = self._guess()
        if guess:
            text, found = guess
            button = self._form("/start", "이걸로 시작", style="go", key=found.key) if found else ""
            return f"<p>{html.escape(text)}</p>{button}{sub}"
        return ('<p class="now">지금 하는 일 없음</p>'
                f'<p>{self._status_text()}</p><p class="clock">00:00:00</p>{sub}')

    def _top(self, items, current, spent):
        """알림 문구, 질문 또는 타이머, 끝내기, 공부 모드."""
        notice, self._notice = self._notice, ""
        parts = [f'<p class="notice">{html.escape(notice)}</p>'] if notice else []
        todo = next((t for t in items if t.key == current), None)
        # 15분이면 닫히는 제안만 타이머 자리를 쓴다. 답할 때까지 남는 것은 그 아래에 둔다.
        parts.append(self._suggestions() or self._timer(todo, spent))
        if todo:
            parts.append(self._form("/finish", "끝내기", key=todo.key))
            if session.cancelable(self.store, self.clock.now()) == todo.key:
                parts.append(self._form("/cancel", "취소", style="plain", key=todo.key))
        if control.is_hand_study(self.store):
            parts.append(f'<p>공부 모드 중</p>{self._form("/study_off", "끄기")}')
        parts.append(self._study_notice())
        parts += [self._weekly_html(), self._plan_html(current), self._offers(),
                  self._candidates()]
        return f'<section id="top">{"".join(parts)}</section>'

    def _listed(self):
        """(남은 일, 오늘 직접 체크한 일)."""
        now = self.clock.now()
        marks = self.store.done_marks()
        checked = [t for t in todos.list_todos(self.store, include_done=True, now=now)
                   if t.done and t.key in marks and marks[t.key][0]
                   and from_text(marks[t.key][1]).date() == now.date()]
        return self._todos(), checked

    def _resuming(self, items) -> str | None:
        offer = self.store.latest_resume_offer()
        todo = offer and next((t for t in items if t.key == offer["todo_key"]), None)
        return todo.key if todo and not todo.submitted else None

    def _today_routines(self) -> list[dict]:
        """오늘이 차례인 확인된 반복 일."""
        now = self.clock.now()
        return [row for row in self.store.routines()
                if row["answer"] == 1 and row["active"] and decide._routine_day(row, now)
                and routine.allowed(self.store, self.cfg, row)]

    def _group_of(self, todo, today_keys) -> str:
        if todo.key in today_keys:
            return "today"
        if todo.due is None:
            return "long"
        days = (todo.due.date() - self.clock.now().date()).days
        return "today" if days <= 1 else "week" if days <= 7 else "long"

    def _routine_line(self, row):
        name = html.escape(routine.label(self.store, row["kind"], row["value"]))
        if self._icons():
            face = ('<img src="/icon/my:0" alt="" width="48" height="48">'
                    f'<span class="name">{name}</span><span class="note">반복 일</span>')
            start = self._form("/routine/start", face, style="icon", id=row["id"])
            panel = self._routine_panel(f"routine:{row['id']}", "⋯", [row])
            return f'<li class="cell routine">{start}{panel}</li>'
        when = f"{row['minute'] // 60:02d}:{row['minute'] % 60:02d}"
        summary = (f'<span class="title">{name}</span>'
                   f'<span class="note">반복 일 · {when}</span>')
        panel = self._routine_panel(f"routine:{row['id']}", summary, [row])
        return (f'<li class="todo routine"><div class="info">{panel}</div>'
                f'{self._form("/routine/start", "시작", style="go", id=row["id"])}</li>')

    def _list(self, current, resuming) -> str:
        """세 칸의 줄. 칸 안에서는 이어할 일, 마감순, 체크한 일 순."""
        items, checked = self._listed()
        spent = totals.by_task(self.store, self.cfg, self.clock.now())
        routines = self._today_routines()
        today_keys = {resuming} | {r["value"] for r in routines if r["kind"] == "todo"}
        rows = {name: [] for name, _ in _GROUPS}
        met = []  # 오늘 추천을 채운 일은 "오늘" 칸 아래로
        for todo in items:
            recommended, today = self._recommended(todo, spent.get(todo.key))
            if recommended:
                today_keys.add(todo.key)
                if today >= recommended and todo.key != resuming:
                    met.append(todo)
        for todo in sorted(items, key=lambda t: t.key != resuming):
            if todo in met:
                continue
            rows[self._group_of(todo, today_keys)].append((todo, spent.get(todo.key)))
        lines = {name: [self._line(t, current, s, resuming) for t, s in found]
                 for name, found in rows.items()}
        lines["today"] += [self._routine_line(r) for r in routines if r["kind"] != "todo"]
        lines["today"] += [self._line(t, current, spent.get(t.key), resuming)
                           for t in met + checked]

        parts = []
        for name, title in _GROUPS:
            folded = self._folded(name)
            mark = "" if name == "today" else "▸ " if folded else "▾ "
            label = f'<span>{mark}{title}</span> <span class="count">({len(lines[name])})</span>'
            if name != "today":
                label = (f'<form method="post" action="/fold">'
                         f'<input type="hidden" name="token" value="{self.token}">'
                         f'<input type="hidden" name="group" value="{name}">'
                         f'<button class="head">{label}</button></form>')
            parts.append(f'<li class="group" data-group="{name}">{label}</li>')
            if not folded:
                parts += lines[name]
        return "".join(parts)

    @staticmethod
    def _why(reason) -> str:
        """[왜?]: 펼치면 결정 기록의 이유 한 줄."""
        line = (reason or "").splitlines()[0] if reason else ""
        return (f'<details class="why"><summary>왜?</summary>{html.escape(line)}</details>'
                if line else "")

    def _mini_top(self, path, fields, now):
        if fields.get("on") not in ("0", "1"):
            return self._reply(400, "켜기 또는 끄기만 받아요")
        self.store.set_setting("mini_top", fields["on"])

    def _weekly_close(self, path, fields, now):
        weekly.close(self.store, now)

    def _weekly_html(self):
        found = weekly.banner(self.store, self.cfg, self.clock.now())
        if not found:
            return ""
        lines = "".join(f"<li>{html.escape(line)}</li>" for line in found)
        return (f'<div class="weekly"><p class="sub">이번 주에 배운 것</p><ul>{lines}</ul>'
                + self._form("/weekly", "닫기") + "</div>")

    def _plan_edit(self, path, fields, now):
        code = plan.change(self.store, self.cfg, now, self._todos(), fields.get("op", ""), fields)
        if code != 200:
            return self._reply(code, {400: "고칠 수 없는 값", 404: "목록에 없는 할 일",
                                      409: "지금은 고칠 수 없어요"}[code])

    def _plan_editor(self, saved):
        """고치는 중: 줄마다 ↑ ↓ ✕, 길이, 시작 시각. 아래에 [+ 넣기]."""
        rows = []
        for index, item in enumerate(saved["items"]):
            if item["kind"] != "todo":
                rows.append(f"<li>{html.escape(item['text'])}</li>")
                continue
            moves = "".join(self._form("/plan/edit", label, op=op, index=index)
                            for op, label in (("up", "↑"), ("down", "↓"), ("remove", "✕")))
            options = "".join(
                f'<option value="{n}"{" selected" if n == item["minutes"] else ""}>'
                f"{totals.duration(n * 60)}</option>" for n in plan.LENGTHS)
            length = self._form("/plan/edit", "길이", f'<select name="value">{options}</select> ',
                                op="length", index=index)
            clock = "" if item["start"] is None else f"{item['start'] // 60:02d}:{item['start'] % 60:02d}"
            start = self._form("/plan/edit", "시각",
                               f'<input name="value" value="{clock}" size="5" placeholder="HH:MM"> ',
                               op="start", index=index)
            rows.append(f"<li>{html.escape(item['text'])}{moves}{length}{start}</li>")
        taken = {i["key"] for i in saved["items"]}
        choices = "".join(f'<option value="{html.escape(t.key)}">{html.escape(t.title)}</option>'
                          for t in self._todos() if not t.done and t.key not in taken)
        add = (self._form("/plan/edit", "+ 넣기", f'<select name="key">{choices}</select> ', op="add")
               if choices else "<p>+ 넣기: 넣을 할 일 없음</p>")
        return (f'<p class="sub">오늘 계획 고치기</p><ul class="plan">{"".join(rows)}</ul>{add}'
                + self._form("/plan", "이대로 하기", action="accept"))

    def _plan_reply(self, path, fields, now):
        if not plan.respond(self.store, now, fields.get("action", "")):
            return self._reply(409, "지금 답할 수 있는 계획이 없어요.")

    def _plan_html(self, current):
        """위 칸의 오늘 계획. 이유는 [왜?]를 눌러야 보인다."""
        now = self.clock.now()
        saved = plan.show(self.store, self.cfg, now, self._todos())
        if saved is None:
            return ""
        minute = now.hour * 60 + now.minute
        parts = []
        for item in saved["items"]:
            if (item.get("alerted") == "sent" and item["key"] != current
                    and 0 <= minute - item["start"] < plan.ALERT_WINDOW_MIN):
                parts.append(f"<p>{html.escape(item['title'])} 할 시간이에요</p>"
                             + self._form("/start", "지금 시작", key=item["key"]))
        lines = "".join(
            f"<li>{html.escape(i['text'])} {self._why(i['why'])}</li>" for i in saved["items"])
        if saved["state"] == "editing":
            parts.append(self._plan_editor(saved))
        elif saved["state"] == "shown":
            parts.append(f'<p class="sub">오늘 계획</p><ul class="plan">{lines}</ul>'
                         + self._form("/plan", "이대로 하기", action="accept")
                         + self._form("/plan", "고치기", action="edit")
                         + self._form("/plan", "닫기", action="close"))
        else:
            parts.append(f'<details class="plan"><summary>오늘 계획</summary>'
                         f'<ul class="plan">{lines}</ul>'
                         + self._form("/plan", "고치기", action="edit") + "</details>")
        return "".join(parts)

    def _fold(self, path, fields, now):
        name = fields.get("group", "")
        if name not in ("week", "long"):
            return self._reply(400, "접을 수 없는 칸")
        self.store.set_setting(f"fold_{name}", "0" if self._folded(name) else "1")

    def _folded(self, name) -> bool:
        """"길게 하는 일"은 처음에 접혀 있다."""
        if name == "today":
            return False
        value = self.store.get_setting(f"fold_{name}")
        return value == "1" or (name == "long" and value != "0")

    def _routine_start(self, path, fields, now):
        number = _number(fields.get("id"))
        row = next((r for r in self._today_routines()
                    if r["id"] == number and r["kind"] != "todo"), None)
        if row is None:
            return self._reply(404, "오늘 열 수 있는 반복 일이 아니에요.")
        opened = launcher.open_one(self.store, self.cfg, row["kind"], row["value"],
                                   self.list_windows(), self.opener)
        self._notice = (f"{row['value']} 열음" if opened
                        else f"{row['value']}: 열려 있거나 못 엶")

    def _page(self):
        tab = self._selected_tab()
        if tab != "todos":
            return self._calendar() if tab == "calendar" else self._screentime()
        for todo in self._todos():
            env_remove.update(self.store, todo.key, self.clock.now())
        items, _ = self._listed()
        current = session.current(self.store)
        spent = totals.by_task(self.store, self.cfg, self.clock.now())
        lines = self._list(current, self._resuming(items))
        state = self._state()
        return self._document(
            f"{self._top(items, current, spent)}"
            f'<ul id="todos"{" class=\"icons\"" if self._icons() else ""}>{lines}</ul>'
            f"{self._add_forms()}{self._footer('todos')}", state=state)

    def _state(self) -> str:
        """화면을 새로 그려야 하는지 보는 값. 내용은 담지 않는다."""
        items, checked = self._listed()
        parts = (
            session.current(self.store), session.is_auto(self.store),
            control.is_hand_study(self.store), control.is_paused(self.store),
            self._status_text(), coach.level(self.store), self._resuming(items),
            str(self.clock.now().date()), self._theme(),
            [r["id"] for r in coach.open_suggestions(self.store, self.clock.now())],
            [(t.key, t.title, str(t.due), t.done) for t in items + checked], self.store.goals(),
            [(r["id"], r["answer"], r["active"]) for r in self.store.routines()],
            sorted(self.store.routine_auto()),
            [(p["state"], p["version"]) for p in [self.store.day_plan(str(self.clock.now().date()))] if p],
            [env_remove.chips(self.store, t.key, self.clock.now()) for t in items],
            [totals.by_task(self.store, self.cfg, self.clock.now()).get(key, totals.NONE)[0] // 60
             for key in sorted(self.store.goals())])
        return hashlib.sha256(repr(parts).encode()).hexdigest()

    def _done(self, path, fields, now):
        key, done = fields.get("key", ""), path == "/done"
        items, checked = self._listed()
        if not any(t.key == key for t in (items if done else checked)):
            return self._reply(404, "목록에 없는 할 일이에요. 새로고침해 주세요.")
        with self.store.locked():
            if done and session.current(self.store) == key:
                session.stop(self.store, now, self.cfg.interval_sec)
                control.set_hand_study(self.store, False)
            todos.set_done(self.store, key, done, now)

    def _env_remove(self, path, fields, now):
        key, item = fields.get("key", ""), (fields.get("kind", ""), fields.get("item", ""))
        if not any(t.key == key for t in self._todos()) or item not in self._targets(key):
            return self._reply(404, "뺄 수 없는 항목이에요. 새로고침해 주세요.")
        self.store.add_env_removed(key, *item, "user", now)

    def _env_restore(self, path, fields, now):
        if not self.store.restore_env(fields.get("key", ""), fields.get("kind", ""),
                                      fields.get("item", ""), now):
            return self._reply(404, "되돌릴 항목이 없어요. 새로고침해 주세요.")

    def _pause(self, path, fields, now):
        control.set_paused(self.store, fields.get("on") == "1", now)

    def _config(self, path, fields, now):
        if not self.config_path.is_file():
            return self._reply(404, "설정 파일이 없어요. config.example.toml 을 config.toml 로 "
                                    "복사해 주세요.")
        notepad = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "notepad.exe")
        self.opener(str(self.config_path), notepad)

    def _wipe(self, path, fields, now):
        if fields.get("confirm") != "1":
            return self._reply(400, "확인이 필요해요")
        self.store.wipe_all()
        self._notice = "기록 전부 지움"

    def _sub_page(self, title, body, back="/settings"):
        return self._document(f'<main><p><a href="{back}">← 돌아가기</a></p>'
                              f"<h2>{title}</h2>{body}</main>")

    def _settings(self):
        paused = control.is_paused(self.store)
        synced = self.store.get_lms_state("synced")
        lms = f"마지막 동기화 {from_text(synced):%m-%d %H:%M}" if synced else "동기화한 적 없음"
        if not self.cfg.lms_url:
            lms += " (지금은 LMS 주소가 설정되지 않음)"
        ai = {True: "켜짐", False: "꺼짐 (규칙만)", None: "알 수 없음"}[self.llm_on]
        error = self.store.last_llm_error()
        ai += f" · {html.escape(self.cfg.llm_provider)}"
        if error:
            ai += f" · 마지막 오류 {html.escape(error)}"
            if self.cfg.llm_provider == "ollama" and error.startswith("URLError"):
                ai += " (Ollama가 꺼져 있는 것 같아요)"
        # 켜짐 = 기록 중. 끄면 일시정지(/pause on=1)
        pause = self._switch("/pause", "기록", not paused, invert=True)
        themes = "".join(
            self._form("/theme", '<i class="band b1"></i><i class="band b2"></i>'
                                 f'<i class="band b3"></i>{label}',
                       style="swatch on" if name == self._theme() else "swatch", aria=label,
                       name=name) for name, (label, _) in page.THEMES.items())
        themes = f'<div class="row"><span class="name">색 테마</span><span class="themes">{themes}</span></div>'
        links = "".join(f'<li><a href="{path}">{name}</a></li>' for path, name in (
            ("/decisions", "결정 기록"), ("/label", "정답 붙이기"),
            ("/help/hotkeys", "단축키 안내"), ("/help/records", "무엇을 기록하나요"),
            ("/help/about", "DeskMate 정보")))
        def group(name):
            return f'<div class="group">{name}</div>'

        return self._sub_page("설정", (
            f"{group('관리')}{self._levels(open_=True)}{pause}{self._routines()}"
            f"{group('보기')}{themes}{self._view_forms()}{self._mini_forms()}"
            f"{group('아이콘')}{self._app_icon_forms()}"
            f"{group('기타')}{self._learned()}<h3>설정 파일</h3>{self._form('/config', '설정 파일 열기')}"
            f'<h3>연결 상태</h3><p>LMS: {lms}</p><p>로컬 AI: {ai}</p><ul>{links}</ul>'
            '<p><a class="danger" href="/wipe">기록 전부 지우기</a></p>'), back="/")

    def _learned(self) -> str:
        found = weekly.lines(self.store, self.cfg, self.clock.now())
        items = "".join(f"<li>{html.escape(line)}</li>" for line in found)
        return f"<h3>이번 주에 배운 것</h3><ul>{items or '<li>아직 없음</li>'}</ul>"

    def _mini_forms(self) -> str:
        on = mini.on_top(self.store)
        return self._switch("/mini/top", "미니 아이콘 항상 맨 앞에", on)

    def _view_forms(self) -> str:
        return self._seg("보기 방식", [
            (label, (name == "icon") == self._icons(), "/view", {"view": name})
            for name, label in (("list", "목록"), ("icon", "아이콘"))])

    def _icon_row(self, title, which, route) -> str:
        """미리보기, 이름, [바꾸기](누르면 DeskMate 가 여는 열기 창), [되돌리기]."""
        return (f'<div class="row iconrow"><img class="pic" src="{self._preview_url(which)}" alt="">'
                f'<span class="name">{title}</span><span class="acts">'
                + self._form(f"{route}/pick", "바꾸기", style="go")
                + self._form(f"{route}/reset", "되돌리기") + "</span></div>")

    def _app_icon_forms(self) -> str:
        return (self._icon_row("트레이 아이콘", "tray", "/appicon")
                + self._icon_row("미니 아이콘", "mini", "/miniicon"))

    def _wipe_page(self):
        return self._sub_page("기록 전부 지우기", (
            "<p>사용 기록을 모두 지웁니다. 되돌릴 수 없어요. 직접 넣은 일, 완료 표시, "
            "LMS 내용은 남습니다.</p>"
            + self._form("/wipe", "전부 지우기", style="danger", confirm="1")))

    def _help_hotkeys(self):
        rows = (("화면 열기", self.cfg.hotkey_open), ("일시정지 / 다시 기록", self.cfg.hotkey_pause),
                ("공부 모드 켜기 / 끄기", self.cfg.hotkey_hand_study))
        return self._sub_page("단축키 안내", "<ul>" + "".join(
            f"<li>{name}: {html.escape(key or '없음')}</li>" for name, key in rows)
            + "</ul><p>바꾸려면 설정 파일을 고친 뒤 DeskMate를 다시 시작하세요.</p>")

    def _help_records(self):
        return self._sub_page("무엇을 기록하나요", "<ul>" + "".join(f"<li>{t}</li>" for t in (
            f"{self.cfg.interval_sec}초마다 시각, 맨 앞 창의 프로그램 이름과 창 제목",
            "소리를 내는 프로그램과 읽을 수 있으면 그 창 제목",
            "화면 잠금과 절전은 자리 비움",
            "할 일을 할 때 열었던 파일 이름과 웨일·크롬 방문 기록의 주소",
            "제외 목록의 프로그램은 창 제목을 저장하지 않음",
            "제외 단어에 걸리면 '기록 제외'로만 남김",
            "기록은 이 컴퓨터의 data 폴더에만 저장",
            "설정에서 외부 AI를 고르면 가린 제목이 밖으로 나감")) + "</ul>")

    def _help_about(self):
        license_text = html.escape(_FONT_LICENSE.read_text("utf-8"))
        return self._sub_page("DeskMate 정보", (
            f"<p>버전 {__version__}</p><p>글꼴: Neo둥근모 (SIL Open Font License 1.1)</p>"
            f"<pre>{license_text}</pre>"))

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
            '<main><p><a href="/">← 돌아가기</a></p>'
            + table("결정", ("시각", "관찰", "행동", "이유"),
                    [(d["ts"], d["observed"], d["action"], d["reason"])
                     for d in self.store.decisions()])
            + table("개입 검토", ("시각", "종류", "규칙 결정", "LLM 결정", "이유", "문장"),
                    [(r["ts"], r["kind"], r["rule_action"], send[r["llm_send"]], r["reason"],
                      r["message"]) for r in self.store.reviews()[::-1][:50]])
            + table("LLM 호출", ("시각", "용도", "모델", "보낸 것", "받은 것", "이유", "결과"),
                    [(c["ts"], c["purpose"], c["model"], c["sent"], c["received"], c["reason"],
                      c["outcome"]) for c in self.store.llm_calls()]) + "</main>")

    def _label_sample(self, path, fields, now):
        if not labels.make_sample(self.store, self.cfg, now):
            return self._reply(409, f"아직 {labels.SIZE}개를 뽑을 만큼 기록이 없어요.")

    def _label(self, path, fields, now):
        ts, choice = fields.get("ts", ""), fields.get("choice", "")
        if not labels.answer(self.store, self.cfg, ts, choice, now):
            return self._reply(400, "고를 수 없는 답")

    def _label_page(self, back=0):
        """하나씩 보여준다. 시스템의 분류, 그때 시작한 일, 칸 이름은 보이지 않는다.

        back: N번째로 최근에 답한 틱을 다시 고른다 (백스페이스).
        """
        items = labels.items(self.store)
        home = '<p><a href="/">← 돌아가기</a></p>'
        old = (items and labels.period(self.store) is None
               and all(i["category"] is None for i in items))
        if not items or old:
            button = "최근 3일에서 새로 뽑기" if old else "표본 만들기"
            return self._document(
                f"{home}<p>최근 {labels.DAYS}일(오늘 포함) 기록에서 {labels.SIZE}개를 뽑아 "
                f"정답을 붙입니다.</p>{self._form('/label/sample', button)}")
        done = sum(i["category"] not in (None, labels.SKIP) for i in items)
        if back > 0:
            item = labels.answered(self.store, back)
        else:
            item = next((i for i in items if i["category"] is None), None)
            item = item if done < labels.SIZE else None
        body = f'{home}<p class="count">{done} / {labels.SIZE}</p>'
        if self.store.get_state("label_test"):
            since, until = labels.period(self.store)
            body += f'<p class="sub">시험용 표본 {since:%m-%d} ~ {until:%m-%d}</p>'
        if item:
            body += ("<p class=\"sub\">숫자 키로 고르면 바로 저장돼요. 0·스페이스는 모르겠음, "
                     "백스페이스는 바로 전 것 다시 고르기.</p>" + self._label_item(item, back))
        elif back > 0:
            body += '<p>더 앞의 답이 없어요. <a href="/label">계속하기</a></p>'
        else:
            body += "<p>모두 붙였어요.</p>"
        return self._document(body)

    def _label_item(self, item, back=0):
        ts = from_text(item["ts"])
        span = timedelta(minutes=5)
        records = self.store.records_between(ts - span, ts + span)

        def hidden(record):
            return record.presence == "excluded" or any(
                has_excluded_word(t, self.cfg.exclude_words) for t in (record.app, record.title))

        def text(record):
            if hidden(record):
                return "(기록 제외)"
            sound = ", ".join(a.app for a in record.audio
                              if not has_excluded_word(a.app, self.cfg.exclude_words))
            title = (record.title or "")[:60]
            return f"{record.app} · {title}" + (f" (소리: {sound})" if sound else "")

        runs = []  # [처음, 끝, 내용, 그 틱인지]
        for record in records:
            now = to_text(record.ts) == item["ts"]
            if runs and runs[-1][2] == text(record):
                runs[-1][1], runs[-1][3] = record.ts, runs[-1][3] or now
            else:
                runs.append([record.ts, record.ts, text(record), now])

        def line(first, last, content, now):
            when = f"{first:%H:%M}" + (f"–{last:%H:%M}" if f"{last:%H:%M}" != f"{first:%H:%M}" else "")
            row = html.escape(f"{when} {content}")
            return f"<li><strong>{row}</strong></li>" if now else f"<li>{row}</li>"

        current = next((r for r in records if to_text(r.ts) == item["ts"]), None)
        front = (html.escape(text(current)) if current and not hidden(current)
                 else "(볼 수 없음: 모르겠음을 고르세요)")
        choices = [("1", "study", "공부"), ("2", "rest", "휴식"), ("3", "away", "자리 비움")]
        for number, todo in enumerate(labels.todos_at(self.store, ts), start=4):
            choices.append((str(number) if number <= 9 else "", todo.key, todo.title))
        choices.append(("0", labels.SKIP, "모르겠음"))
        buttons = ""
        for key, value, name in choices:
            form = self._form("/label", html.escape(f"{key} {name}" if key else name),
                              ts=item["ts"], choice=value)
            buttons += form.replace("<form ", f'<form data-key="{key}" ', 1) if key else form
        day = "월화수목금토일"[ts.weekday()]
        again = (' <a href="/label?back=1">← 바로 전 것 다시 고르기</a>'
                 if back == 0 and labels.answered(self.store, 1) else "")
        return (f"<p><strong>{ts:%m-%d} ({day}) {ts:%H:%M:%S}</strong> {front}</p>"
                f"<ul>{''.join(line(*run) for run in runs)}</ul>"
                f'<div id="keys" data-back="/label?back={back + 1}">{buttons}</div>{again}')

    def _suggestions(self):
        parts = []
        for row in coach.open_suggestions(self.store, self.clock.now()):
            if row["kind"] == "classify":
                parts.append('<p class="sub">물어볼 게 있어요</p>' + self._question(row))
                continue
            buttons = "".join(self._form("/react", label, id=row["id"], button=name)
                              for name, label in _BUTTONS)
            why = self._why(self.store.decision_reason(row["id"]))
            parts.append(f'<p class="sub">제안</p><p>{html.escape(row["message"])}</p>{why}{buttons}')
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

    def _levels(self, open_=False):
        current = coach.level(self.store)
        extra = {"back": "settings"} if open_ else {}
        if open_:
            return self._seg("관리 정도", [(label, value == current, "/level", {"level": value})
                                        for value, label in _LEVELS.items()], **extra)
        buttons = "".join(self._form("/level", label, level=value, **extra)
                          for value, label in _LEVELS.items())
        return (f'<details class="level"><summary>관리: {_LEVELS[current]}</summary>'
                f"{buttons}</details>")

    def _seg(self, name, choices, **extra) -> str:
        """이름은 왼쪽, 붙어 있는 칸 버튼 줄은 오른쪽. 고른 칸은 버튼 색으로 채운다."""
        buttons = "".join(self._form(path, label, style="seg on" if chosen else "seg",
                                     **fields, **extra) for label, chosen, path, fields in choices)
        return (f'<div class="row"><span class="name">{name}</span>'
                f'<span class="seg">{buttons}</span></div>')

    def _routine_rows(self):
        """(행, 설명) — 답을 기다리거나 챙기는 중인 반복 일."""
        for row in self.store.routines():
            wanted = row["answer"] is None or (row["answer"] == 1 and row["active"])
            if not wanted or not routine.allowed(self.store, self.cfg, row):
                continue
            unit = _UNITS.get(row["unit"]) or f"{WEEKDAYS[row['weekday']]}요일"
            name = html.escape(routine.label(self.store, row["kind"], row["value"]))
            when = f"{row['minute'] // 60:02d}:{row['minute'] % 60:02d}"
            yield row, f"{unit} {when} · {name}"

    def _routine_buttons(self, row, **extra):
        if row["answer"] is None:
            return (self._form("/routine", "맞다", id=row["id"], answer="yes", **extra)
                    + self._form("/routine", "아니다", id=row["id"], answer="no", **extra))
        return (self._mode_buttons(row, **extra)
                + self._form("/routine", "그만 챙기기", id=row["id"], answer="stop", **extra))

    def _candidates(self):
        """메인 창의 질문: 아직 답하지 않은 반복 일 하나. 나머지는 설정에도 있다."""
        for row, text in self._routine_rows():
            if row["answer"] is None:
                return (f'<p class="sub">물어볼 게 있어요 · 반복 일</p><p>{text}</p>'
                        f"{self._routine_buttons(row)}")
        return ""

    def _routines(self):
        lines = "".join(f"<li>{text}{self._routine_buttons(row, back='settings')}</li>"
                        for row, text in self._routine_rows())
        return f"<h3>반복 일</h3><ul>{lines or '<li>아직 없음</li>'}</ul>"

    def _offers(self):
        key = self._resuming(self._todos())
        if key is None:
            return ""
        if any(r["kind"] == "resume" and r["target"] == key
               for r in coach.open_suggestions(self.store, self.clock.now())):
            return ""  # 위의 제안 버튼으로 충분하다
        todo = next(t for t in self._todos() if t.key == key)
        return (f'<p class="sub">제안</p><p>{html.escape(resume.message(todo.title))}</p>'
                f"{self._form('/resume', '다시 열기', key=todo.key)}")


def _number(text) -> int:
    """정수가 아니면 없는 id(-1)."""
    return int(text) if text and text.isascii() and text.isdigit() and len(text) < 19 else -1


def make_server(app, port) -> HTTPServer:
    class Handler(BaseHTTPRequestHandler):
        timeout = 5

        def _serve(self):
            try:
                declared = max(int(self.headers.get("Content-Length") or 0), 0)
                length = min(declared, body_limit(self.path))
                body = self.rfile.read(length) if self.command == "POST" else b""
                if self.command == "POST" and self.path in _UPLOADS:
                    # 남은 것을 읽어 버려야 브라우저가 거절 안내를 받는다.
                    left = min(declared - length, 10 * _MAX_UPLOAD_BODY)
                    while left > 0 and (chunk := self.rfile.read(min(left, 65536))):
                        left -= len(chunk)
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
