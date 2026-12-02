"""요구사항 10-C — 토큰은 .env 의 CANVAS_TOKEN 에서만. 임시 파일과 가짜 토큰만 쓴다."""
import pytest

from lms_fakes import TOKEN


def _env(tmp_path, data):
    path = tmp_path / ".env"
    path.write_bytes(data)
    return path


@pytest.mark.parametrize("text", [
    f"CANVAS_TOKEN={TOKEN}\n",
    f'CANVAS_TOKEN="{TOKEN}"\n',
    f"CANVAS_TOKEN='{TOKEN}'\n",
    f"\ufeffCANVAS_TOKEN={TOKEN}\r\n",
    f"# 주석\r\nOTHER=zzz\r\nCANVAS_TOKEN={TOKEN}\r\n",
])
def test_load_token(tmp_path, text):
    from deskmate.envfile import load_token

    assert load_token(_env(tmp_path, text.encode("utf-8"))) == TOKEN


@pytest.mark.parametrize("text", [None, "", "OTHER=SECRET-OTHER\n", "CANVAS_TOKEN=\n",
                                  'CANVAS_TOKEN=""\n'])
def test_missing_token_names_only_the_key(tmp_path, text):
    from deskmate.config import ConfigError
    from deskmate.envfile import load_token

    path = tmp_path / ".env" if text is None else _env(tmp_path, text.encode())
    with pytest.raises(ConfigError, match="CANVAS_TOKEN") as error:
        load_token(path)
    assert "SECRET-OTHER" not in str(error.value)


def test_environment_variable_is_ignored(tmp_path, monkeypatch):
    from deskmate.config import ConfigError
    from deskmate.envfile import load_token

    monkeypatch.setenv("CANVAS_TOKEN", TOKEN)
    with pytest.raises(ConfigError):
        load_token(tmp_path / ".env")
