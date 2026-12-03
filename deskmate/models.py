"""기록에 쓰는 자료형과 상수."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))

ACTIVE, READING, AWAY = "active", "reading", "away"
EXCLUDED = "excluded"  # 기록 제외 단어에 걸린 틱
OWN = "own"  # DeskMate 화면을 보며 입력한 틱 (Record.reason). 흐름을 끊지 않고 분류도 하지 않는다


@dataclass(frozen=True)
class AudioSource:
    app: str
    title: str | None


@dataclass(frozen=True)
class Window:
    """보이는 최상위 창 하나."""
    app: str
    exe_path: str
    title: str | None


@dataclass(frozen=True)
class Activity:
    """틱 하나의 해석. file 은 맨 앞 창의 파일 이름."""
    ts: datetime
    category: str | None
    todo_key: str | None
    rule: int
    file: str | None = None


@dataclass(frozen=True)
class MediaSession:
    """재생 중인 브라우저. app 은 "chrome.exe" | "whale.exe"."""
    app: str
    title: str


@dataclass(frozen=True)
class Sample:
    """프로브가 한 순간에 읽은 원본. 그대로 저장하지 않는다."""
    ts: datetime
    app: str
    title: str
    idle_seconds: float
    locked: bool
    audio: tuple[AudioSource, ...] = ()
    windows: tuple["Window", ...] = ()
    media: tuple[MediaSession, ...] = ()
    media_error: str = ""  # 미디어 정보를 못 읽었을 때의 예외 종류


@dataclass(frozen=True)
class Record:
    ts: datetime
    app: str
    title: str | None
    presence: str
    reason: str
    audio: tuple[AudioSource, ...] = ()


@dataclass(frozen=True)
class IdleSpan:
    start: datetime
    end: datetime


@dataclass(frozen=True)
class Event:
    ts: datetime
    kind: str
    detail: str = ""
