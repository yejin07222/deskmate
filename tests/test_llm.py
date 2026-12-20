"""19-상한, 19-대체, 19-요청, 19-설정, 19-모델 — 가짜 Ollama 전송 함수와 가짜 SDK 객체만 쓴다."""
import json
import sys

import pytest

from conftest import db_bytes
from lms_fakes import query
from stage5 import config, rows
from stage6 import KEY, FakeSDK, choice, make_llm, schema_of

SCHEMA = {"type": "object", "additionalProperties": False,
          "required": ["choice", "confidence", "reason"],
          "properties": {"choice": {"type": "string", "enum": ["T1", "study", "rest", "unknown"]},
                         "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                         "reason": {"type": "string"}}}
PROVIDERS = ("ollama", "anthropic")


@pytest.fixture
def anthropic_cfg(data_dir):
    return config(data_dir, llm_provider="anthropic")


def ask(llm, purpose="classify"):
    return llm.ask(purpose, {"title": "가짜 창"}, SCHEMA)


def calls(data_dir):
    return rows(data_dir, "llm_calls", "purpose, model, sent, received, reason")


def check_saved(data_dir, model):
    ((purpose, saved_model, sent, received, reason),) = calls(data_dir)
    assert (purpose, saved_model, reason) == ("classify", model, "가짜 이유")
    assert "가짜 창" in json.dumps(json.loads(sent), ensure_ascii=False)
    assert json.loads(received) == choice("study")


@pytest.mark.parametrize("settings, url, model", [
    ({}, "http://127.0.0.1:11434", "gemma3:4b"),
    ({"llm_model": "fake-model:1b", "ollama_url": "http://127.0.0.1:12345"},
     "http://127.0.0.1:12345", "fake-model:1b"),
])
def test_ollama_request(store, data_dir, clock, settings, url, model):
    sdk = FakeSDK(choice("study"))
    llm = make_llm(store, config(data_dir, **settings), clock, sdk, key=None)
    assert ask(llm) == choice("study")

    (request,) = sdk.requests
    assert sdk.clients == []  # 외부 SDK 는 만들지 않는다
    assert (request["method"], request["url"]) == ("POST", url + "/api/chat")
    assert request["timeout"] == 180
    body = request["body"]
    assert body["model"] == model and body["stream"] is False
    assert schema_of(request) == SCHEMA
    assert body["options"]["temperature"] == 0
    assert 0 < body["options"]["num_predict"] <= 1024
    assert body["keep_alive"] == "30s"
    assert "가짜 창" in sdk.sent
    check_saved(data_dir, model)


def test_ollama_sends_no_key(store, cfg, clock):
    sdk = FakeSDK(choice("study"))
    ask(make_llm(store, cfg, clock, sdk, key=KEY))
    assert KEY not in sdk.sent
    names = {name.lower() for name in sdk.requests[0]["headers"]}
    assert not names & {"authorization", "x-api-key"}


@pytest.mark.parametrize("settings, model", [
    ({}, "claude-haiku-5-5"), ({"llm_model": "fake-claude"}, "fake-claude")])
def test_anthropic_request(store, data_dir, clock, settings, model):
    sdk = FakeSDK(choice("study"))
    cfg = config(data_dir, llm_provider="anthropic", **settings)
    assert ask(make_llm(store, cfg, clock, sdk)) == choice("study")

    (client,), (request,) = sdk.clients, sdk.requests
    assert client["api_key"] == KEY
    assert client["max_retries"] == 0 and client["timeout"] == 20
    assert request["model"] == model
    assert request["thinking"] == {"type": "disabled"}
    assert request["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    assert 0 < request["max_tokens"] <= 1024
    assert "가짜 창" in sdk.sent and KEY not in sdk.sent
    check_saved(data_dir, model)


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


BAD_ANSWERS = [
    (RuntimeError("FAKE-ERROR-DETAIL"), "end_turn"),
    (TimeoutError("FAKE-ERROR-DETAIL"), "end_turn"),
    (ConnectionRefusedError("FAKE-ERROR-DETAIL"), "end_turn"),  # 서버가 안 켜져 있음
    (choice(), "refusal"),
    ('{"choice": "stu', "length"),
    ("그냥 글", "end_turn"),
    (choice("T9"), "end_turn"),
    ({"choice": "study", "reason": "x"}, "end_turn"),
    (choice("study", confidence="sure"), "end_turn"),
]


def fails_then_waits(llm, sdk, clock, data_dir):
    assert ask(llm) is None
    clock.advance(9 * 60)
    assert ask(llm) is None
    assert len(sdk.requests) == 1

    sdk.answer, sdk.stop_reason, sdk.status = choice(), "end_turn", 200
    clock.advance(61)
    assert ask(llm) == choice()
    raw = db_bytes(data_dir)
    assert KEY.encode() not in raw and b"FAKE-ERROR-DETAIL" not in raw


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("answer, stop_reason", BAD_ANSWERS)
def test_failure_waits_10_minutes(store, clock, data_dir, provider, answer, stop_reason):
    sdk = FakeSDK(answer, stop_reason)
    llm = make_llm(store, config(data_dir, llm_provider=provider), clock, sdk)
    fails_then_waits(llm, sdk, clock, data_dir)


@pytest.mark.parametrize("status", [302, 404, 500])
def test_ollama_bad_status(store, cfg, clock, data_dir, status):
    """리다이렉트도 따라가지 않고 실패로 본다."""
    sdk = FakeSDK(status=status)
    fails_then_waits(make_llm(store, cfg, clock, sdk, key=None), sdk, clock, data_dir)


def test_failures_count_toward_limit(store, data_dir, clock):
    sdk = FakeSDK(RuntimeError("x"))
    llm = make_llm(store, config(data_dir, llm_daily_limit=1), clock, sdk)
    ask(llm)
    sdk.answer = choice()
    clock.advance(11 * 60)
    assert ask(llm) is None and len(sdk.requests) == 1


def test_no_key_no_client(store, anthropic_cfg, clock):
    sdk = FakeSDK()
    assert ask(make_llm(store, anthropic_cfg, clock, sdk, key=None)) is None
    assert sdk.clients == [] and sdk.requests == []


def test_environment_key_not_used(store, anthropic_cfg, clock, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    sdk = FakeSDK()
    assert ask(make_llm(store, anthropic_cfg, clock, sdk, key=None)) is None
    assert sdk.clients == []


def test_package_missing(store, anthropic_cfg, clock, monkeypatch, data_dir):
    monkeypatch.setitem(sys.modules, "anthropic", None)  # import 하면 ImportError
    from deskmate.llm import LLM

    assert ask(LLM(store, anthropic_cfg, clock, key=KEY)) is None
    assert KEY.encode() not in db_bytes(data_dir)
    assert query(data_dir, "SELECT COUNT(*) FROM llm_calls")[0][0] <= 1


@pytest.mark.parametrize("value", ["0", "5m"])
def test_ollama_keep_alive_setting(store, data_dir, clock, value):
    sdk = FakeSDK(choice("study"))
    ask(make_llm(store, config(data_dir, ollama_keep_alive=value), clock, sdk, key=None))
    assert sdk.requests[0]["body"]["keep_alive"] == value
