"""요구사항 41 — MCP 서버 (PLAN.md 8단계). 가짜 데이터만 쓴다.

테스트가 정하는 약속:
- mcp_server.build(store, cfg, clock, opener, list_windows, resolve=None, playing=None) -> MCPServer
- 도구 결과와 리소스 본문은 JSON
"""
import asyncio
import json
import os
import queue
import subprocess
import sys
import threading
from datetime import timedelta

import pytest

from conftest import ROOT, T0, make_config, run_ticks
from lms_fakes import BASE, seed_assignment, seed_course
from stage3 import Desk, Opener, add_todo, audio, show, start, started

WEEK = "deskmate://deadlines/week"
HIDDEN = "(가린 이름)"
MARK = "ZZMARK"
URL = f"{BASE}/courses/1/assignments/11?{MARK}url"
READ = {"list_todos", "today_summary"}
WRITE = {"add_todo", "start_todo"}


@pytest.fixture(scope="module")
def runner():
    """윈도우의 이벤트 루프는 만들 때 내부 소켓을 연결한다. 네트워크 차단보다 먼저 만든다."""
    with asyncio.Runner() as r:
        r.get_loop()
        yield r


@pytest.fixture
def cfg(data_dir):
    return make_config(data_dir, lms_url=BASE, exclude_words=("비밀일기",))


@pytest.fixture
def opener():
    return Opener()


@pytest.fixture
def mcp(runner, store, cfg, clock, opener):
    return Mcp(runner, store, cfg, clock, opener)


class Mcp:
    def __init__(self, runner, store, cfg, clock, opener):
        self.runner, self.store, self.cfg = runner, store, cfg
        self.clock, self.opener = clock, opener
        self.seen = []  # 클라이언트가 받은 모든 글

    def _run(self, action):
        from mcp import Client
        from deskmate import mcp_server

        server = mcp_server.build(self.store, self.cfg, self.clock, self.opener, lambda: ())

        async def go():
            async with Client(server) as client:
                return await action(client)

        got = self.runner.run(go())
        self.seen.append(got.model_dump_json())
        return got

    def tools(self):
        return {t.name: t for t in self._run(lambda c: c.list_tools()).tools}

    def resources(self):
        return [str(r.uri) for r in self._run(lambda c: c.list_resources()).resources]

    def call(self, name, **args):
        got = self._run(lambda c: c.call_tool(name, args))
        assert not got.is_error, got.content[0].text
        return json.loads(got.content[0].text)

    def refused(self, name, **args):
        """거절되면 그 문구."""
        from mcp import MCPError

        try:
            got = self._run(lambda c: c.call_tool(name, args))
        except MCPError as e:
            self.seen.append(str(e))
            return str(e)
        assert got.is_error
        return got.content[0].text

    def week(self):
        return json.loads(self._run(lambda c: c.read_resource(WEEK)).contents[0].text)


def names(result):
    return [t["title"] for t in result["todos"]]


def add(store, title, due=None):
    from deskmate import todos

    return todos.add(store, title, due=due)


def snapshot(store):
    return store.tasks(), store.launches(), started(store)


def test_listing(mcp):
    """1"""
    tools = mcp.tools()
    assert set(tools) == READ | WRITE
    for name, tool in tools.items():
        assert tool.annotations.read_only_hint is (name in READ)
    assert mcp.resources() == [WEEK]


def test_write_tools_off(runner, store, data_dir, clock, opener):
    """2"""
    off = Mcp(runner, store, make_config(data_dir, mcp_write_tools=False), clock, opener)
    key = add_todo(store)
    before = snapshot(store)

    assert set(off.tools()) == READ
    off.refused("add_todo", title="가짜 새 일")
    off.refused("start_todo", key=key)
    assert snapshot(store) == before and opener.opened == []
    assert off.resources() == [WEEK]


def test_write_tools_setting(tmp_path):
    """2"""
    from deskmate.config import ConfigError, load_config

    path = tmp_path / "config.toml"
    assert load_config(None).mcp_write_tools is True
    for text, value in (("false", False), ("true", True)):
        path.write_text(f"mcp_write_tools = {text}\n", encoding="utf-8")
        assert load_config(path).mcp_write_tools is value
    for text in ('"false"', "0", "1"):
        path.write_text(f"mcp_write_tools = {text}\n", encoding="utf-8")
        with pytest.raises(ConfigError):
            load_config(path)


def test_no_raw_records(mcp, tmp_path, store, data_dir, probe, clock, opener):
    """3"""
    seed_course(data_dir, name=f"{MARK}course")
    seed_assignment(data_dir, 11, url=URL, due_at="2026-12-04T23:59:00+09:00")
    desk = Desk(tmp_path / f"{MARK}folder")
    report = desk.window("winword.exe", f"report.docx - {MARK}title")
    recorder = desk.recorder(mcp.cfg, store, probe, clock)
    start(store, "lms:11", clock)
    probe.audio = audio("spotify.exe")
    show(probe, report, desk.music)
    run_ticks(recorder, clock, 5)
    clock.advance(3600)

    listed = mcp.call("list_todos")
    assert set(listed) == {"todos"}
    assert set(listed["todos"][0]) == {"key", "title", "due"}
    assert set(mcp.week()["todos"][0]) == {"key", "title", "due"}
    assert set(mcp.call("today_summary")) == {"seconds"}
    assert set(mcp.call("add_todo", title="가짜 새 일")) == {"key"}
    opener.failing = set(desk.paths.values()) | {URL}
    got = mcp.call("start_todo", key="lms:11")
    assert set(got) == {"title", "opened", "failed", "paused"}
    assert got["failed"] > 0 and opener.opened  # 열 것이 실제로 있었다
    mcp.refused("start_todo", key="my:999")

    everything = "\n".join(mcp.seen)
    for secret in (MARK, "report.docx", "winword", "spotify", "canvas.example.com",
                   str(tmp_path)):
        assert secret.casefold() not in everything.casefold()


def test_unexpected_error_is_hidden(mcp, store, monkeypatch):
    """3"""
    from deskmate import todos

    def crash(*args, **kwargs):
        raise OSError(rf"C:\FakeApps\{MARK}.db")

    monkeypatch.setattr(todos, "list_todos", crash)
    assert MARK not in mcp.refused("list_todos")
    events = store.events_between(T0 - timedelta(days=1), T0 + timedelta(days=1))
    assert [e.detail for e in events if e.kind == "mcp_error"] == ["OSError"]


@pytest.mark.parametrize("title", [
    "비밀일기 정리", "https://x.invalid/a 읽기", "www.example.invalid 보기",
    "example.invalid/page 보기", r"C:\FakeApps\a.docx 고치기", "/home/fake/a.txt 고치기",
    r"\\fake\share\a 보기"])
def test_hidden_names(mcp, store, title):
    """4"""
    key = add(store, title, due="2026-12-04")
    assert names(mcp.call("list_todos")) == [HIDDEN]
    assert names(mcp.week()) == [HIDDEN]
    assert mcp.call("start_todo", key=key)["title"] == HIDDEN


def test_ordinary_name_is_kept(mcp, store):
    """4"""
    add(store, "가짜 1/2장 읽기: 요약")
    assert names(mcp.call("list_todos")) == ["가짜 1/2장 읽기: 요약"]


def test_list_todos(mcp, store, clock):
    """5"""
    from deskmate import todos

    add(store, "마감 없음")
    add(store, "나중", due="2026-12-20")
    add(store, "먼저", due="2026-12-03T09:00")
    todos.set_done(store, add(store, "끝난 일", due="2026-12-03"), True, clock.now())

    got = mcp.call("list_todos")
    assert names(got) == ["먼저", "나중", "마감 없음"]
    assert got["todos"][0]["due"] == "2026-12-03T09:00:00+09:00"
    assert got["todos"][2]["due"] is None


def test_today_summary(mcp, store, clock):
    """5"""
    from deskmate.models import Activity

    ticks = ["task"] * 4 + ["study"] * 3 + ["rest"] * 2 + ["away"] + [None]
    store.add_activities([Activity(T0 - timedelta(seconds=5 * (n + 1)), c, None, 8)
                          for n, c in enumerate(ticks)])
    store.add_activities([Activity(T0 - timedelta(days=1), "task", None, 8)])

    assert mcp.call("today_summary") == {"seconds": {
        "과제": 20, "공부": 15, "휴식": 10, "자리 비움": 5, "기록 제외": 5}}


def test_add(mcp, store):
    """6"""
    key = mcp.call("add_todo", title="  가짜 새 일 ", due="2026-12-05")["key"]
    assert mcp.call("list_todos")["todos"] == [
        {"key": key, "title": "가짜 새 일", "due": "2026-12-05T23:59:00+09:00"}]


@pytest.mark.parametrize("args", [
    {"title": "   "}, {"title": "가짜 일", "due": f"{MARK}"}])
def test_add_refused(mcp, store, args):
    """6"""
    assert MARK not in mcp.refused("add_todo", **args)
    assert store.tasks() == []


def test_start(mcp, store, data_dir, opener):
    """7"""
    seed_course(data_dir)
    seed_assignment(data_dir, 11, url=URL)

    got = mcp.call("start_todo", key="lms:11")
    assert got == {"title": "가짜 과제 11", "opened": 1, "failed": 0, "paused": False}
    assert opener.opened == [URL]
    assert started(store) == "lms:11"
    assert [r["source"] for r in store.launches()] == ["mcp"]


def test_start_failure_and_pause(mcp, store, data_dir, opener, clock):
    """7"""
    from deskmate import control

    seed_course(data_dir)
    seed_assignment(data_dir, 11, url=URL)
    opener.failing = {URL}
    control.set_paused(store, True, clock.now())

    got = mcp.call("start_todo", key="lms:11")
    assert (got["opened"], got["failed"], got["paused"]) == (0, 1, True)


def test_start_refused(mcp, store, opener, clock):
    """7: 없는 key 와 끝난 일"""
    from deskmate import todos

    done = add_todo(store)
    todos.set_done(store, done, True, clock.now())
    for key in ("my:999", done, URL):
        assert MARK not in mcp.refused("start_todo", key=key)
    assert store.launches() == [] and started(store) is None and opener.opened == []


def test_week_resource(mcp, store, clock):
    """8: T0 는 2026-12-02(수). 이번 주는 11-30(월)~12-06(일)."""
    from deskmate import todos

    add(store, "지난주", due="2026-11-29T23:59")
    add(store, "월요일", due="2026-11-30T00:00")
    add(store, "일요일", due="2026-12-06T23:59")
    add(store, "다음 주", due="2026-12-07T00:00")
    add(store, "마감 없음")
    todos.set_done(store, add(store, "끝난 일", due="2026-12-03"), True, clock.now())

    assert names(mcp.week()) == ["월요일", "일요일"]


def test_evaluation_skips_mcp_start(store, cfg, clock):
    """9"""
    from deskmate import evaluate

    yesterday = clock.now() - timedelta(days=1)
    store.add_launch(yesterday, "start", "my:1", [])
    store.add_launch(yesterday + timedelta(hours=1), "mcp", "my:1", [])

    assert evaluate.report(store, cfg, clock.now())["environment"]["launches"] == 1


def test_stdio(tmp_path):
    """10: 가짜 설정과 임시 폴더만 쓴다."""
    config = tmp_path / "config.toml"
    config.write_text(
        f"data_dir = '{tmp_path / 'data'}'\nbrowser_history_dirs = []\n"
        "search_folders = []\n", encoding="utf-8")
    code = ("import sys, pathlib; import deskmate.__main__ as m; "
            "m.CONFIG_PATH = pathlib.Path(sys.argv[1]); sys.exit(m.main(['mcp']))")
    process = subprocess.Popen(
        [sys.executable, "-c", code, str(config)], cwd=ROOT, encoding="utf-8",
        env={**os.environ, "PYTHONPATH": str(ROOT)},
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    lines = queue.Queue()

    def read():
        for line in process.stdout:
            lines.put(line)
        lines.put(None)

    threading.Thread(target=read, daemon=True).start()

    def send(**message):
        process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        process.stdin.flush()

    def receive():
        line = lines.get(timeout=30)
        assert line is not None, "서버가 끝남"
        return json.loads(line)  # MCP 메시지가 아닌 글이 있으면 실패

    try:
        send(id=1, method="initialize", params={
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "fake", "version": "0"}})
        assert receive()["id"] == 1
        send(method="notifications/initialized")
        send(id=2, method="tools/list")
        got = receive()
        assert {t["name"] for t in got["result"]["tools"]} == READ | WRITE
        process.stdin.close()
        process.wait(timeout=30)
        while (rest := lines.get(timeout=5)) is not None:
            json.loads(rest)
    finally:
        process.kill()
