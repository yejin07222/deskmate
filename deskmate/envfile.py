""".env 에서 이름을 준 키 하나만 읽는다. 다른 줄은 해석하지 않는다."""
from pathlib import Path

from .config import ConfigError

KEY = "CANVAS_TOKEN"


def load_token(env_path, name=KEY) -> str:
    """오류 문구에는 키 이름만 넣는다. 파일 내용은 넣지 않는다."""
    try:
        text = Path(env_path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        raise ConfigError(f".env 파일을 읽지 못함: {name} 가 필요함") from None
    for line in text.splitlines():
        key, separator, value = line.partition("=")
        if separator and key.strip() == name:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            if value:
                return value
    raise ConfigError(f".env 에 {name} 가 없음")
