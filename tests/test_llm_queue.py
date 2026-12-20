"""로컬 AI 실패 줄이기 (PLAN.md ⑬). 가짜 전송 함수만 쓴다. 실제 네트워크 없음."""
import threading
import urllib.error

from conftest import wait_until
from stage5 import config, rows
from stage6 import FakeSDK, choice, make_llm
from test_edit import app  # noqa: F401  (app 은 fixture)
from test_llm import ask
from ui_helpers import get


class Slow(FakeSDK):
    """첫 요청은 release 될 때까지 답하지 않는다."""

    def __init__(self, first_error=None):
        super().__init__(choice("study"))
        self.gate, self.first_error = threading.Event(), first_error
        self.running, self.most, self.count = 0, 0, 0


def slow_llm(store, data_dir, clock, sdk):
    llm = make_llm(store, config(data_dir), clock, sdk, key=None)
    real = llm._transport

    def transport(request, timeout):
        sdk.count += 1
        number = sdk.count
        sdk.running += 1
        sdk.most = max(sdk.most, sdk.running)
        try:
            if number == 1:
                assert sdk.gate.wait(5)
                if sdk.first_error:
                    raise sdk.first_error
            return real(request, timeout)
        finally:
            sdk.running -= 1

    llm._transport = transport
    return llm


def both(llm, sdk):
    """첫 분류가 답을 기다리는 동안 둘째 분류를 부른다. (답 목록, 둘째 스레드, 첫째 스레드)."""
    got = []
    first = threading.Thread(target=lambda: got.append(ask(llm)), daemon=True)
    first.start()
    wait_until(lambda: sdk.count == 1)
    second = threading.Thread(target=lambda: got.append(ask(llm)), daemon=True)
    second.start()
    second.join(0.3)
    assert second.is_alive() and sdk.count == 1  # 기다린다
    return got, first, second


def finish(sdk, *threads):
    sdk.gate.set()
    for thread in threads:
        thread.join(5)
        assert not thread.is_alive()


def test_one_at_a_time(store, data_dir, clock):
    """1"""
    sdk = Slow()
    llm = slow_llm(store, data_dir, clock, sdk)
    got, first, second = both(llm, sdk)
    assert ask(llm, "review") is None and ask(llm, "message") is None  # 알림은 안 기다린다
    finish(sdk, first, second)
    assert got == [choice("study")] * 2 and sdk.most == 1
    assert [r[0] for r in rows(data_dir, "llm_calls", "purpose")] == ["classify"] * 2


def test_waiter_gives_up_after_failure(store, data_dir, clock):
    """2"""
    sdk = Slow(first_error=TimeoutError())
    llm = slow_llm(store, data_dir, clock, sdk)
    got, first, second = both(llm, sdk)
    finish(sdk, first, second)
    assert got == [None, None] and sdk.count == 1


def test_connection_failure_named(app, store, data_dir, clock):
    """3"""
    def down(request, timeout):
        raise urllib.error.URLError(ConnectionRefusedError("FAKE-ERROR-DETAIL"))

    llm = make_llm(store, config(data_dir), clock, FakeSDK(choice()), key=None)
    llm._transport = down
    assert ask(llm) is None
    assert store.last_llm_error() == "URLError ConnectionRefusedError"
    text = get(app)
    assert "Ollama가 꺼져 있는 것 같아요" in text and "FAKE-ERROR-DETAIL" not in text
