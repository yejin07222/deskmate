"""19-상한, 19-대체, 19-요청 — 가짜 SDK 객체만 쓴다."""
import json
import sys

import pytest

from conftest import db_bytes
from lms_fakes import query
from stage5 import config, rows
from stage6 import KEY, FakeSDK, choice, make_llm

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["choice", "reason"],
          "properties": {"choice": {"type": "string", "enum": ["T1", "study", "rest", "unknown"]},
                         "reason": {"type": "string"}}}


def ask(llm, purpose="classify"):
    return llm.ask(purpose, {"title": "가짜 창"}, SCHEMA)


def test_request(store, cfg, clock, data_dir):
    sdk = FakeSDK(choice("study"))
    assert ask(make_llm(store, cfg, clock, sdk)) == choice("study")

    (client,), (request,) = sdk.clients, sdk.requests
    assert client["api_key"] == KEY
    assert client["max_retries"] == 0 and client["timeout"] == 20
    assert request["model"] == "claude-haiku-5-5"
    assert request["thinking"] == {"type": "disabled"}
    assert request["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    assert 0 < request["max_tokens"] <= 1024
    assert "가짜 창" in sdk.sent and KEY not in sdk.sent

    ((purpose, sent, received, reason),) = rows(
        data_dir, "llm_calls", "purpose, sent, received, reason")
    assert purpose == "classify" and reason == "가짜 이유"
    assert "가짜 창" in json.dumps(json.loads(sent), ensure_ascii=False)
    assert json.loads(received) == choice("study")


def test_daily_limit_shared_and_resets(store, data_dir, clock):
    sdk = FakeSDK()
    llm = make_llm(store, config(data_dir, llm_daily_limit=3), clock, sdk)
    got = [ask(llm, p) for p in ("classify", "review", "message", "classify", "review")]
    assert len(sdk.requests) == 3 and got[3:] == [None, None]

    # 재시작해도 같은 날이면 상한은 그대로
    assert ask(make_llm(store, config(data_dir, llm_daily_limit=3), clock, sdk)) is None
    clock.advance(24 * 3600)
    assert ask(llm) == choice()
    assert len(sdk.requests) == 4


@pytest.mark.parametrize("answer, stop_reason", [
    (RuntimeError("FAKE-ERROR-DETAIL"), "end_turn"),
    (TimeoutError("FAKE-ERROR-DETAIL"), "end_turn"),
    (choice(), "refusal"),
    ('{"choice": "stu', "max_tokens"),
    ("그냥 글", "end_turn"),
    ({"choice": "T9", "reason": "x"}, "end_turn"),
    ({"reason": "x"}, "end_turn"),
])
def test_failure_waits_10_minutes(store, cfg, clock, data_dir, answer, stop_reason):
    sdk = FakeSDK(answer, stop_reason)
    llm = make_llm(store, cfg, clock, sdk)
    assert ask(llm) is None
    clock.advance(9 * 60)
    assert ask(llm) is None
    assert len(sdk.requests) == 1

    sdk.answer, sdk.stop_reason = choice(), "end_turn"
    clock.advance(61)
    assert ask(llm) == choice()
    raw = db_bytes(data_dir)
    assert KEY.encode() not in raw and b"FAKE-ERROR-DETAIL" not in raw


def test_failures_count_toward_limit(store, data_dir, clock):
    sdk = FakeSDK(RuntimeError("x"))
    llm = make_llm(store, config(data_dir, llm_daily_limit=1), clock, sdk)
    ask(llm)
    sdk.answer = choice()
    clock.advance(11 * 60)
    assert ask(llm) is None and len(sdk.requests) == 1


def test_no_key_no_client(store, cfg, clock):
    sdk = FakeSDK()
    assert ask(make_llm(store, cfg, clock, sdk, key=None)) is None
    assert sdk.clients == [] and sdk.requests == []


def test_environment_key_not_used(store, cfg, clock, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    sdk = FakeSDK()
    assert ask(make_llm(store, cfg, clock, sdk, key=None)) is None
    assert sdk.clients == []


def test_package_missing(store, cfg, clock, monkeypatch, data_dir):
    monkeypatch.setitem(sys.modules, "anthropic", None)  # import 하면 ImportError
    from deskmate.llm import LLM

    assert ask(LLM(store, cfg, clock, key=KEY)) is None
    assert KEY.encode() not in db_bytes(data_dir)
    assert query(data_dir, "SELECT COUNT(*) FROM llm_calls")[0][0] <= 1
