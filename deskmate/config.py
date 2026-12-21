"""설정 파일(config.toml) 읽기."""
import dataclasses
import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = PROJECT_ROOT / "config.toml"


class ConfigError(Exception):
    pass


def _browser_dirs() -> tuple[str, ...]:
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return ()
    return tuple(str(Path(base) / name / "User Data")
                 for name in ("Google/Chrome", "Naver/Naver Whale"))


@dataclass(frozen=True)
class Config:
    interval_sec: int = 5
    idle_threshold_sec: int = 180
    long_idle_sec: int = 3600
    idle_away_sec: int = 900  # 입력이 이만큼 없으면 공부 모드와 문서여도 자리 비움
    # 할 일 이름이나 연결 파일로 정해지지 않을 때 먼저 보는 프로그램 종류
    game_programs: tuple[str, ...] = (
        "League of Legends.exe", "LeagueClient.exe", "LeagueClientUx.exe")
    work_programs: tuple[str, ...] = (
        "hwp.exe", "winword.exe", "powerpnt.exe", "excel.exe", "onenote.exe", "acrord32.exe",
        "acrobat.exe", "notepad.exe", "code.exe", "devenv.exe", "pycharm64.exe", "idea64.exe",
        "windowsterminal.exe", "powershell.exe", "cmd.exe", "claude.exe")
    # "시작"한 일이 있어도 그 일로 치지 않는 메신저 (원래 규칙으로 분류하고 쉬는 시간처럼 센다)
    messenger_programs: tuple[str, ...] = ("discord.exe", "kakaotalk.exe")
    audio_peak_threshold: float = 0.001
    exclude_apps: tuple[str, ...] = ()
    exclude_words: tuple[str, ...] = ()
    study_programs: tuple[str, ...] = ()
    study_title_patterns: tuple[str, ...] = ("강의", "과제", "lecture")
    study_extensions: tuple[str, ...] = (
        ".pdf", ".ppt", ".pptx", ".doc", ".docx", ".hwp", ".hwpx", ".ipynb")
    hotkey_pause: str = "ctrl+alt+shift+p"
    hotkey_hand_study: str = "ctrl+alt+shift+h"
    hotkey_open: str = "ctrl+alt+shift+o"  # 할 일 페이지 열기. "" 이면 등록하지 않는다
    data_dir: Path = PROJECT_ROOT / "data"
    lms_url: str = ""
    web_port: int = 8765
    rest_words: tuple[str, ...] = (
        "넷플릭스", "netflix", "LeagueClient.exe", "League of Legends.exe")
    search_folders: tuple[str, ...] = field(default_factory=lambda: tuple(
        str(Path.home() / name) for name in ("Documents", "Downloads", "Desktop")))
    # 크롬과 웨일의 "User Data" 폴더. [] 이면 방문 기록을 읽지 않는다.
    browser_history_dirs: tuple[str, ...] = field(default_factory=_browser_dirs)
    work_hours: tuple[str, ...] = ("19:00-23:00",)  # 평소 작업 시간대
    class_times: tuple[str, ...] = ()  # "월 09:00-10:30"
    alerts_per_hour_quiet: int = 1
    alerts_per_hour_normal: int = 3
    alerts_per_hour_strict: int = 6
    llm_provider: str = "ollama"  # "ollama" | "anthropic"
    llm_model: str = ""  # 비우면 제공자 기본값
    ollama_url: str = "http://127.0.0.1:11434"  # 127.0.0.1 만
    ollama_keep_alive: str = "30s"  # 답한 뒤 모델을 메모리에 두는 시간. "0" 은 바로 내림
    llm_daily_limit: int = 100
    ask_daily_limit: int = 5
    mcp_write_tools: bool = True  # MCP 의 할 일 추가와 시작


WEEKDAYS = "월화수목금토일"
_SPAN = re.compile(r"([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-4]):([0-5]\d)")


def parse_span(text) -> tuple[int, int] | None:
    """"HH:MM-HH:MM" 을 (시작, 끝) 분으로. 형식이 틀리면 None."""
    match = _SPAN.fullmatch(text)
    if not match:
        return None
    start = int(match[1]) * 60 + int(match[2])
    end = int(match[3]) * 60 + int(match[4])
    return (start, end) if start < end <= 24 * 60 else None


def parse_class(text) -> tuple[int, int, int] | None:
    """"월 09:00-10:30" 을 (요일 월=0, 시작, 끝) 으로."""
    day, _, rest = text.partition(" ")
    span = parse_span(rest)
    if len(day) != 1 or day not in WEEKDAYS or span is None:
        return None
    return (WEEKDAYS.index(day), *span)


def parse_ollama_url(text) -> bool:
    """내 컴퓨터(127.0.0.1)만. 다른 이름, 사용자 정보, 경로는 받지 않는다."""
    match = re.fullmatch(r"http://127\.0\.0\.1:([0-9]{1,5})", text)
    return bool(match) and 0 < int(match[1]) < 65536


def parse_keep_alive(text) -> bool:
    """"0" 이나 숫자+단위. 계속 올려 두는 음수는 받지 않는다."""
    return bool(re.fullmatch(r"0|[0-9]+(ms|s|m|h)", text))


_FORMATS = {"work_hours": parse_span, "class_times": parse_class}
_STRINGS = {"llm_provider": lambda v: v in ("ollama", "anthropic"),
            "ollama_url": parse_ollama_url,
            "ollama_keep_alive": parse_keep_alive}


def _convert(key, value, default):
    if isinstance(default, bool):  # int 검사보다 먼저
        if isinstance(value, bool):
            return value
    elif key == "data_dir":
        if isinstance(value, str) and value:
            return PROJECT_ROOT / value  # 절대 경로면 그대로 유지된다
    elif isinstance(default, tuple):
        if isinstance(value, list) and all(isinstance(v, str) for v in value):
            check = _FORMATS.get(key)
            if check is None or all(check(v) for v in value):
                return tuple(value)
    elif isinstance(default, str):
        if isinstance(value, str) and _STRINGS.get(key, lambda v: True)(value):
            return value
    elif isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        if isinstance(default, float) or isinstance(value, int):
            return value
    raise ConfigError(f"설정 값이 잘못됨: {key}")


def load_config(path: Path | None = None) -> Config:
    """path 가 없거나 파일이 없으면 기본값."""
    config = Config()
    if path is None or not Path(path).exists():
        return config
    try:
        with open(path, "rb") as f:
            raw = tomllib.load(f)
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise ConfigError(f"설정 파일 문법 오류: {e}") from e

    known = {f.name for f in dataclasses.fields(Config)}
    changes = {}
    for key, value in raw.items():
        if key not in known:
            raise ConfigError(f"알 수 없는 설정 키: {key}")
        changes[key] = _convert(key, value, getattr(config, key))
    return dataclasses.replace(config, **changes)
