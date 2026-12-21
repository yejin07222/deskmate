"""MCP 서버 (stdio, 요구사항 41). 할 일 이름과 시간 숫자만 내보낸다.

저장소의 행을 그대로 넘기지 않고, 내보낼 항목만 새로 만든다.
"""
import contextlib
import re
from datetime import timedelta
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ToolError
from mcp.types import ToolAnnotations

from . import coach, control, launcher, todos
from .privacy import has_excluded_word

WEEK_URI = "deskmate://deadlines/week"
HIDDEN = "(가린 이름)"
_CATEGORIES = {"task": "과제", "study": "공부", "rest": "휴식", "away": "자리 비움",
               None: "기록 제외"}
# 주소, 도메인/경로, 드라이브 경로, 네트워크 경로, 유닉스 경로
_LOCATION = re.compile(
    r"://|www\.|[a-z0-9-]\.[a-z]{2,}/|(?<![a-z])[a-z]:[\\/]|\\\\|(?<!\S)~?/[^\s/]+/",
    re.IGNORECASE)
_READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
_WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)


class _App:
    def __init__(self, store, cfg, clock, opener, list_windows, resolve, playing):
        self.store, self.cfg, self.clock = store, cfg, clock
        self.opener, self.list_windows = opener, list_windows
        self.resolve, self.playing = resolve, playing

    def _name(self, title) -> str:
        hidden = has_excluded_word(title, self.cfg.exclude_words) or _LOCATION.search(title)
        return HIDDEN if hidden else title

    def _item(self, todo) -> dict:
        return {"key": todo.key, "title": self._name(todo.title),
                "due": todo.due.isoformat() if todo.due else None}

    def _open_todos(self) -> list:
        items = todos.list_todos(self.store, now=self.clock.now())
        return [t for t in items if not t.done]

    def list_todos(self) -> dict:
        return {"todos": [self._item(t) for t in self._open_todos()]}

    def week(self) -> dict:
        today = self.clock.now().replace(hour=0, minute=0, second=0, microsecond=0)
        monday = today - timedelta(days=today.weekday())
        end = monday + timedelta(days=7)
        # 7일 넘게 지난 항목을 빼는 기본 목록은 이번 주를 모두 담는다.
        return {"todos": [self._item(t) for t in self._open_todos()
                          if t.due and monday <= t.due < end]}

    def today_summary(self) -> dict:
        now = self.clock.now()
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        seconds = dict.fromkeys(_CATEGORIES.values(), 0)
        for activity in self.store.activity_between(midnight, now):
            seconds[_CATEGORIES[activity.category]] += self.cfg.interval_sec
        return {"seconds": seconds}

    def add_todo(self, title, due) -> dict:
        try:
            return {"key": todos.add(self.store, title, due=due)}
        except todos.TodoError:  # 문구에 입력값이 들어 있어 옮기지 않는다
            raise ToolError("이름이 비었거나 마감 형식이 잘못됨 "
                            "(예: 2026-01-31 또는 2026-01-31T18:00)") from None

    def start_todo(self, key) -> dict:
        todo = next((t for t in self._open_todos() if t.key == key), None)
        if todo is None:
            raise ToolError("남은 할 일에 없는 key")
        now = self.clock.now()
        if self.resolve is not None:
            try:
                self.resolve()
            except Exception as e:  # 주소를 못 찾아도 나머지는 연다
                self.store.add_event(now, "history_error", type(e).__name__)
        windows = self.list_windows()
        playing = self.playing() if self.playing else ()
        coach.accept_by_start(self.store, key, now)
        number = launcher.launch(self.store, self.cfg, key, now, windows, self.opener,
                                 source="mcp", playing=playing)
        results = [i["result"] for i in self.store.launch_items(number) if i["set"] == "ours"]
        return {"title": self._name(todo.title), "opened": results.count("ok"),
                "failed": len(results) - results.count("ok"),
                "paused": control.is_paused(self.store)}

    @contextlib.contextmanager
    def guard(self, error=ToolError):
        """예외 문구에는 경로나 제목이 섞일 수 있어 종류만 남긴다."""
        try:
            yield
        except ToolError:
            raise
        except Exception as e:
            self.store.add_event(self.clock.now(), "mcp_error", type(e).__name__)
            raise error(f"처리하지 못함 (오류: {type(e).__name__})") from None


def build(store, cfg, clock, opener, list_windows, resolve=None, playing=None) -> MCPServer:
    app = _App(store, cfg, clock, opener, list_windows, resolve, playing)
    server = MCPServer("deskmate", log_level="CRITICAL")

    @server.tool(title="남은 할 일", annotations=_READ)
    def list_todos() -> dict[str, Any]:
        """남은 할 일의 key, 이름, 마감."""
        with app.guard():
            return app.list_todos()

    @server.tool(title="오늘 한 일", annotations=_READ)
    def today_summary() -> dict[str, Any]:
        """오늘 0시부터의 분류별 시간(초)."""
        with app.guard():
            return app.today_summary()

    @server.resource(WEEK_URI, name="이번 주 마감", mime_type="application/json")
    def week() -> dict[str, Any]:
        """이번 주(월~일) 마감인 남은 할 일."""
        with app.guard(ResourceError):
            return app.week()

    if not cfg.mcp_write_tools:
        return server

    @server.tool(title="할 일 추가", annotations=_WRITE)
    def add_todo(title: str, due: str | None = None) -> dict[str, Any]:
        """할 일을 추가한다. due 는 YYYY-MM-DD 또는 YYYY-MM-DDTHH:MM (한국 시간)."""
        with app.guard():
            return app.add_todo(title, due)

    @server.tool(title="할 일 시작", annotations=_WRITE)
    def start_todo(key: str) -> dict[str, Any]:
        """할 일을 시작하고, 지난번에 쓴 파일, 프로그램, 페이지를 이 PC 에서 연다.

        key 는 list_todos 의 값. 사용자가 시작하라고 했을 때만 부른다.
        """
        with app.guard():
            return app.start_todo(key)

    return server
