"""과제별 작업 환경 (요구사항 20)과 "지난번에 열려 있던 것"."""
from collections import Counter
from dataclasses import dataclass

from .store import from_text

SOUND_SHARE = 0.2  # 그 과제 시간의 이만큼 이상 소리를 낸 프로그램이 작업 동반
SESSION_GAP_SEC = 1800


@dataclass(frozen=True)
class Environment:
    files: tuple  # (이름, 경로 | None)
    programs: tuple  # (exe 이름, 실행 파일 경로 | None)
    url: str | None

    @property
    def items(self):
        items = [("file", name) for name, _ in self.files]
        items += [("program", app) for app, _ in self.programs]
        return items + ([("url", self.url)] if self.url else [])


def build(store, key) -> Environment:
    paths = store.file_paths()
    files = tuple((name, paths.get(name)) for name in store.task_file_names(key))
    total, sounding = store.task_sound_ticks(key)
    programs = tuple((app, store.exe_path(app)) for app, count in sorted(sounding.items())
                     if total and count >= SOUND_SHARE * total)
    return Environment(files, programs, store.assignment_url(key))


def last_session(store, key, now) -> list[tuple[str, str]]:
    """그 과제의 마지막 작업 구간(30분 넘게 끊기면 다른 구간)에 열려 있던 항목 전부."""
    ticks = store.task_ticks(key, now)
    if not ticks:
        return []
    start = end = from_text(ticks[-1])
    for text in reversed(ticks[:-1]):
        ts = from_text(text)
        if (start - ts).total_seconds() > SESSION_GAP_SEC:
            break
        start = ts
    items = Counter(("file", s["file_name"]) if s["file_name"] else ("program", s["app"])
                    for s in store.spans_between(start, end))
    return sorted(items)
