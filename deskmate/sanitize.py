"""LLM 에 넣기 전에 제외할 것을 빼고 개인정보 모양을 가린다 (요구사항 19). 순수 함수."""
import re

from .privacy import has_excluded_word, redact_title

MAX_LENGTH = 80
_URL = re.compile(
    r"(?:[a-z][a-z0-9+.-]*://|www\.)[^\s<>\"']+"
    r"|(?<![\w@.-])(?:[a-z0-9-]+\.)+(?:com|net|org|kr|io|edu)(?![\w.-])(?:/[^\s<>\"']*)?", re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PATH = re.compile(
    r"(?:(?<![A-Za-z])[A-Za-z]:|\\\\[^\\/\s]+)(?:[\\/][^\\/:*?\"<>|\r\n\[]*)+"  # 윈도우
    r"|(?<![\w<\]])~?/(?:[^/\s<>]+/)+[^/\s<>]*")
_FILE_TAIL = re.compile(r"[^\\/]*?\.[A-Za-z0-9]{1,5}(?![\w.]).*", re.S)
_SEPARATOR = re.compile(r"\s+[-—–|]\s+")
_PHONE = re.compile(r"(?<!\d)(?:\+82[-. ]?)?0\d{1,2}[-. )]?\d{3,4}[-. ]?\d{4}(?!\d)")
_NUMBER = re.compile(r"\d(?:[-. ]?\d){5,}")


def _path(match) -> str:
    """폴더는 지우고 파일 이름과 그 뒤 제목만 남긴다."""
    last = re.split(r"[\\/]", match[0])[-1]
    if _FILE_TAIL.fullmatch(last):
        return "[경로] " + last
    separator = _SEPARATOR.search(last)
    return "[경로]" + (last[separator.start():] if separator else "")


def mask(text: str | None) -> str:
    text = text or ""
    text = _URL.sub("[주소]", text)
    text = _EMAIL.sub("[이메일]", text)
    text = _PATH.sub(_path, text)
    text = _PHONE.sub("[전화]", text)
    text = _NUMBER.sub("[숫자]", text)
    return text[:MAX_LENGTH]


def blocked(cfg, app: str, *texts) -> bool:
    """제외 앱이거나 제외 단어가 든 항목. 설정이 바뀔 수 있어 넣는 시점에 검사한다."""
    if app and redact_title(app, "", cfg.exclude_apps) is None:
        return True
    return any(has_excluded_word(text, cfg.exclude_words) for text in (app, *texts))
