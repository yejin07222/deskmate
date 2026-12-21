"""1단계 합격 기준 테스트의 공용 도구.

deskmate import 는 함수 안에서 한다. 구현 전에도 테스트가 모두 수집되고 하나씩 실패한다.
"""
import dataclasses
import socket
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

KST = timezone(timedelta(hours=9))
T0 = datetime(2026, 12, 2, 10, 0, 0, tzinfo=KST)


class FakeClock:
    def __init__(self, start=T0):
        self.current = start

    def now(self):
        return self.current

    def advance(self, seconds):
        self.current += timedelta(seconds=seconds)


class FakeProbe:
    """속성을 바꾸면 다음 sample()에 반영된다."""

    def __init__(self, clock):
        self.clock = clock
        self.app = "notepad.exe"
        self.title = "메모 - 메모장"
        self.idle = 0.0
        self.locked = False
        self.audio = ()

    def sample(self):
        from deskmate.models import Sample

        extra = {name: getattr(self, name) for name in ("media", "media_error")
                 if hasattr(self, name)}
        return Sample(**extra, ts=self.clock.now(), app=self.app, title=self.title,
                      idle_seconds=self.idle, locked=self.locked, audio=self.audio,
                      windows=getattr(self, "windows", ()))


def make_config(data_dir, **overrides):
    from deskmate.config import load_config

    config = load_config(None)
    # 테스트가 실제 문서, 다운로드, 바탕 화면을 뒤지지 않게 비운다.
    if hasattr(config, "search_folders"):
        overrides.setdefault("search_folders", ())
    # 실제 방문 기록을 읽지 않게 비운다.
    if hasattr(config, "browser_history_dirs"):
        overrides.setdefault("browser_history_dirs", ())
    return dataclasses.replace(config, data_dir=data_dir, **overrides)


def all_records(store):
    return store.records_between(T0 - timedelta(days=1), T0 + timedelta(days=1))


def run_ticks(recorder, clock, count, interval=5):
    """tick() 하고 시계를 interval 초 넘기기를 count 번 반복."""
    for _ in range(count):
        recorder.tick()
        clock.advance(interval)


def wait_until(condition, timeout=3.0):
    """질문 콜백은 워커 스레드에서 돌 수 있으므로 잠깐 기다린다."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return condition()


def db_bytes(data_dir):
    """DB 본체와 WAL 의 원본 바이트."""
    files = [p for p in Path(data_dir).iterdir() if p.name.endswith((".db", ".db-wal"))]
    assert files, "DB 파일이 없음"
    return b"".join(p.read_bytes() for p in files)


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def probe(clock):
    return FakeProbe(clock)


@pytest.fixture
def data_dir(tmp_path):
    return tmp_path / "data"


@pytest.fixture
def cfg(data_dir):
    return make_config(data_dir)


@pytest.fixture
def store(data_dir):
    from deskmate.store import Store

    s = Store.open(data_dir)
    s.set_setting("fold_long", "0")  # "길게 하는 일"은 처음에 접혀 있다. 다른 테스트는 펼쳐 본다.
    yield s
    s.close()


@pytest.fixture
def recorder(cfg, store, probe, clock):
    from deskmate.recorder import Recorder

    return Recorder(cfg, store, probe, clock)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """테스트에서 실제 네트워크 연결을 시도하면 실패한다."""
    def refuse(*args, **kwargs):
        raise AssertionError("테스트에서 네트워크 연결 시도")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
