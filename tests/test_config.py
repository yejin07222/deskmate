"""요구사항 46 — 기록 제외 단어 설정. 실제 config.toml 은 읽지 않는다."""
import tomllib

import pytest

from conftest import ROOT, T0, all_records


def _load(tmp_path, text):
    from deskmate.config import load_config

    path = tmp_path / "test-config.toml"
    path.write_text(text, encoding="utf-8")
    return load_config(path)


def test_exclude_words_loaded(tmp_path):
    cfg = _load(tmp_path, 'exclude_words = ["SecretApp", "비밀일기"]\n')
    assert cfg.exclude_words == ("SecretApp", "비밀일기")


@pytest.mark.parametrize("text", ["", "exclude_words = []\n"])
def test_no_words_keeps_behavior(tmp_path, data_dir, store, probe, clock, text):
    """46-H: 없거나 빈 목록이면 기존대로 저장한다."""
    import dataclasses

    from deskmate.recorder import Recorder

    cfg = dataclasses.replace(_load(tmp_path, text), data_dir=data_dir)
    assert cfg.exclude_words == ()

    probe.title = "SecretApp - 비밀일기"
    Recorder(cfg, store, probe, clock).tick()

    (row,) = all_records(store)
    assert (row.ts, row.app, row.title) == (T0, "notepad.exe", "SecretApp - 비밀일기")
    assert (row.presence, row.reason) == ("active", "input")


@pytest.mark.parametrize("value", ['"SecretApp"', "1", "true", '["SecretApp", 1]'])
def test_exclude_words_must_be_string_list(tmp_path, value):
    """46-H: 목록이 아니면 ConfigError ("알 수 없는 키"가 아니라 값 오류)."""
    from deskmate.config import ConfigError

    with pytest.raises(ConfigError, match="설정 값이 잘못됨: exclude_words"):
        _load(tmp_path, f"exclude_words = {value}\n")


def test_example_config_has_only_fake_words():
    """46-I"""
    from deskmate.config import load_config

    path = ROOT / "config.example.toml"
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    assert raw.get("exclude_words") == ["SecretApp", "비밀일기"]
    assert load_config(path).exclude_words == ("SecretApp", "비밀일기")


def test_lms_url_loaded(tmp_path):
    """10-C"""
    assert _load(tmp_path, 'lms_url = "https://canvas.example.com"\n').lms_url == \
        "https://canvas.example.com"
    assert _load(tmp_path, "").lms_url == ""


def test_lms_url_must_be_string(tmp_path):
    from deskmate.config import ConfigError

    with pytest.raises(ConfigError, match="설정 값이 잘못됨: lms_url"):
        _load(tmp_path, "lms_url = 1\n")


def test_example_config_has_fake_lms_url():
    from deskmate.config import load_config

    assert load_config(ROOT / "config.example.toml").lms_url == "https://canvas.example.com"


# 3단계 — 16-J
REST_WORDS = ("넷플릭스", "netflix", "LeagueClient.exe", "League of Legends.exe")


def test_rest_words_default_and_override(tmp_path):
    assert _load(tmp_path, "").rest_words == REST_WORDS
    assert _load(tmp_path, 'rest_words = ["가짜게임"]\n').rest_words == ("가짜게임",)
    assert _load(tmp_path, "").web_port == 8765


@pytest.mark.parametrize("value", ['"netflix"', "1", '["netflix", 1]'])
def test_rest_words_must_be_string_list(tmp_path, value):
    from deskmate.config import ConfigError

    with pytest.raises(ConfigError, match="설정 값이 잘못됨: rest_words"):
        _load(tmp_path, f"rest_words = {value}\n")


def test_example_config_rest_words_are_default():
    with open(ROOT / "config.example.toml", "rb") as f:
        raw = tomllib.load(f)
    assert tuple(raw.get("rest_words", ())) == REST_WORDS


# 3단계 — 20-H
def test_search_folders_default_and_override(tmp_path):
    from pathlib import Path

    default = _load(tmp_path, "").search_folders
    assert [Path(f).name for f in default] == ["Documents", "Downloads", "Desktop"]
    assert all(Path(f).is_absolute() for f in default)
    assert _load(tmp_path, 'search_folders = ["C:/fake"]\n').search_folders == ("C:/fake",)
    assert _load(tmp_path, "search_folders = []\n").search_folders == ()


@pytest.mark.parametrize("value", ['"C:/fake"', "1", '["C:/fake", 1]'])
def test_search_folders_must_be_string_list(tmp_path, value):
    from deskmate.config import ConfigError

    with pytest.raises(ConfigError, match="설정 값이 잘못됨: search_folders"):
        _load(tmp_path, f"search_folders = {value}\n")


# 5단계 — 설정
def test_stage5_defaults(tmp_path):
    cfg = _load(tmp_path, "")
    assert cfg.work_hours == ("19:00-23:00",)
    assert cfg.class_times == ()
    assert (cfg.alerts_per_hour_quiet, cfg.alerts_per_hour_normal,
            cfg.alerts_per_hour_strict) == (1, 3, 6)


def test_stage5_values_loaded(tmp_path):
    cfg = _load(tmp_path, 'work_hours = ["09:00-12:00", "19:00-23:00"]\n'
                          'class_times = ["월 09:00-10:30"]\nalerts_per_hour_normal = 5\n')
    assert cfg.work_hours == ("09:00-12:00", "19:00-23:00")
    assert cfg.class_times == ("월 09:00-10:30",)
    assert cfg.alerts_per_hour_normal == 5


@pytest.mark.parametrize("key, value", [
    ("work_hours", '"19:00-23:00"'), ("work_hours", '["19시-23시"]'),
    ("work_hours", '["25:00-26:00"]'), ("class_times", '["09:00-10:30"]'),
    ("class_times", '["Mon 09:00-10:30"]'), ("alerts_per_hour_quiet", "0"),
    ("alerts_per_hour_strict", '"6"')])
def test_stage5_bad_values(tmp_path, key, value):
    from deskmate.config import ConfigError

    with pytest.raises(ConfigError, match=f"설정 값이 잘못됨: {key}"):
        _load(tmp_path, f"{key} = {value}\n")


def test_example_config_stage5():
    with open(ROOT / "config.example.toml", "rb") as f:
        raw = tomllib.load(f)
    assert raw.get("work_hours") == ["19:00-23:00"]
    assert "class_times" in raw
    assert [raw.get(f"alerts_per_hour_{n}") for n in ("quiet", "normal", "strict")] == [1, 3, 6]


# 6단계 — 19-상한
def test_stage6_limits(tmp_path):
    from deskmate.config import load_config

    default = load_config(None)
    assert (default.llm_daily_limit, default.ask_daily_limit) == (100, 5)
    cfg = _load(tmp_path, "llm_daily_limit = 7\nask_daily_limit = 2\n")
    assert (cfg.llm_daily_limit, cfg.ask_daily_limit) == (7, 2)


# 6단계 — 19-설정 (로컬 LLM)
def test_llm_defaults_and_change(tmp_path):
    from deskmate.config import load_config

    default = load_config(None)
    assert (default.llm_provider, default.llm_model, default.ollama_url) == (
        "ollama", "", "http://127.0.0.1:11434")
    cfg = _load(tmp_path, 'llm_provider = "anthropic"\nllm_model = "fake-model"\n'
                          'ollama_url = "http://127.0.0.1:12345"\n')
    assert (cfg.llm_provider, cfg.llm_model, cfg.ollama_url) == (
        "anthropic", "fake-model", "http://127.0.0.1:12345")


@pytest.mark.parametrize("key, value", [
    ("llm_provider", "other"),
    ("ollama_url", "http://localhost:11434"),
    ("ollama_url", "http://192.168.0.2:11434"),
    ("ollama_url", "http://ollama.example.com:11434"),
    ("ollama_url", "http://127.0.0.1.example.com:11434"),
    ("ollama_url", "http://127.0.0.1@example.com:11434"),
    ("ollama_url", "http://user@127.0.0.1:11434"),
    ("ollama_url", "https://127.0.0.1:11434"),
    ("ollama_url", "http://127.0.0.1:11434/path"),
    ("ollama_url", ""),
])
def test_llm_settings_refused(tmp_path, key, value):
    from deskmate.config import ConfigError

    with pytest.raises(ConfigError, match=f"설정 값이 잘못됨: {key}"):
        _load(tmp_path, f'{key} = "{value}"\n')


# Ollama 가 답한 뒤 모델을 메모리에 두는 시간
@pytest.mark.parametrize("value", ["0", "500ms", "30s", "5m", "1h"])
def test_keep_alive(tmp_path, value):
    from deskmate.config import load_config

    assert load_config(None).ollama_keep_alive == "30s"
    assert _load(tmp_path, f'ollama_keep_alive = "{value}"\n').ollama_keep_alive == value


@pytest.mark.parametrize("line", [
    'ollama_keep_alive = ""', 'ollama_keep_alive = "30"', 'ollama_keep_alive = "-1"',
    'ollama_keep_alive = "-1m"', 'ollama_keep_alive = "forever"', 'ollama_keep_alive = 30'])
def test_keep_alive_refused(tmp_path, line):
    from deskmate.config import ConfigError

    with pytest.raises(ConfigError, match="설정 값이 잘못됨: ollama_keep_alive"):
        _load(tmp_path, line + "\n")
