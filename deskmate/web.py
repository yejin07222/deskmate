"""할 일 목록과 "시작" 버튼이 있는 로컬 페이지 (요구사항 21). 127.0.0.1 에만 연다."""
import html
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

from . import launcher, resume, todos

PAGE_TITLE = "DeskMate 할 일"
MAX_BODY = 4096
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
        if method != "POST" or path not in ("/start", "/resume"):
            return self._reply(404, "없음")

        form = parse_qs(body.decode("utf-8", "replace"))
        token = form.get("token", [""])[0]
        if not secrets.compare_digest(token.encode(), self.token.encode()):
            return self._reply(403, "거절")
        # 요청에서는 할 일 key 만 받는다. 열 대상은 저장된 기록에서 정한다.
        key = form.get("key", [""])[0]
        now = self.clock.now()
        if key not in {t.key for t in self._todos()}:
            return self._reply(404, "없는 할 일")
        self._resolve_urls()
        windows = self.list_windows()
        if path == "/start":
            launcher.launch(self.store, self.cfg, key, now, windows, self.opener,
                            playing=self.playing() if self.playing else ())
        else:  # 이어하기는 브라우저가 닫힌 경우에만 주소를 연다
            resume.accept(self.store, self.cfg, key, now, windows, self.opener)
        return 303, {**_HEADERS, "Location": "/"}, b""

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

    def _form(self, path, key, label):
        return (f'<form method="post" action="{path}">'
                f'<input type="hidden" name="token" value="{self.token}">'
                f'<input type="hidden" name="key" value="{html.escape(key)}">'
                f'<button>{label}</button></form>')

    def _line(self, todo):
        text = html.escape(todo.title)
        if todo.course:
            text += f" ({html.escape(todo.course)})"
        if todo.due:
            text += f" · {todo.due:%m-%d %H:%M}"
        return f"<li>{text}{self._form('/start', todo.key, '시작')}</li>"

    def _page(self):
        lines = "".join(self._line(t) for t in self._todos())
        return ('<!doctype html><html lang="ko"><meta charset="utf-8">'
                f"<title>{PAGE_TITLE}</title><h1>{PAGE_TITLE}</h1>"
                f"{self._offers()}<ul>{lines}</ul></html>")

    def _offers(self):
        offer = self.store.latest_resume_offer()
        if offer is None:
            return ""
        todo = next((t for t in self._todos() if t.key == offer["todo_key"]), None)
        if todo is None or todo.submitted:
            return ""
        return (f"<p>{html.escape(resume.message(todo.title))}</p>"
                f"{self._form('/resume', todo.key, '다시 열기')}")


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
