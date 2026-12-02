"""기록에 쓰는 자료형과 상수."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))

ACTIVE, READING, AWAY = "active", "reading", "away"
EXCLUDED = "excluded"  # 기록 제외 단어에 걸린 틱


@dataclass(frozen=True)
class AudioSource:
    app: str
    title: str | None


@dataclass(frozen=True)
class Sample:
    """프로브가 한 순간에 읽은 원본. 그대로 저장하지 않는다."""
    ts: datetime
    app: str
    title: str
    idle_seconds: float
    locked: bool
    audio: tuple[AudioSource, ...] = ()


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
