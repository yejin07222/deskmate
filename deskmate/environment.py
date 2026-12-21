"""과제별 작업 환경 (요구사항 20)과 "지난번에 열려 있던 것"."""
import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

from .history import canonical, clean_url
from .models import KST
from .store import from_text

SOUND_SHARE = 0.2  # 그 과제 시간의 이만큼 이상 소리를 낸 프로그램이 작업 동반
SESSION_GAP_SEC = 1800
TAB_MIN_SEC = 60
MAX_FRONT_TABS = 5
USED_SESSIONS = 3  # 쓴 프로그램은 최근 작업 구간 3번에서 본다
USED_SHARE = 0.1
USED_MIN_SEC = 120
# 윈도우 기본 창과 DeskMate 자신
_NOT_PROGRAMS = {"explorer.exe", "searchhost.exe", "searchapp.exe", "startmenuexperiencehost.exe",
                 "shellexperiencehost.exe", "lockapp.exe", "applicationframehost.exe",
                 "pythonw.exe"}
_NO_LIMIT = datetime(9999, 1, 1, tzinfo=KST)


@dataclass(frozen=True)
class Environment:
    files: tuple  # (이름, 경로 | None)
    programs: tuple  # (exe 이름, 실행 파일 경로 | None)
    url: str | None
    web: tuple = ()  # (지운 주소, 브라우저 exe 이름)
    sound_url: str | None = None  # web 중 소리 낸 탭
    used: tuple = ()  # programs 중 소리 없이 쓰기만 한 것 (작업 동반이 아니다)

    @property
    def items(self):
        items = [("file", name) for name, _ in self.files]
        items += [("program", app) for app, _ in self.programs]
        items += [("web", url) for url, _ in self.web]
        return items + ([("url", self.url)] if self.url else [])


def build(store, key, until=None, interval_sec=5) -> Environment:
    """web 은 until 까지의 마지막 작업 구간에서, 나머지는 그 과제의 전체 기록에서 정한다."""
    paths = store.file_paths()
    files = tuple((name, paths.get(name)) for name in store.task_file_names(key))
    total, sounding = store.task_sound_ticks(key)
    sound_apps = {app for app, count in sounding.items()
                  if total and count >= SOUND_SHARE * total}
    used = _used_programs(store, key, until or _NO_LIMIT, interval_sec) - sound_apps
    programs = tuple((app, store.exe_path(app)) for app in sorted(sound_apps | used))
    lms = store.assignment_url(key)
    web, sound = _web_tabs(store, key, until or _NO_LIMIT, interval_sec, lms)
    asked = store.similar_ask(key)
    if asked and asked["answer"] == 1:  # 물려받은 것: 파일과 프로그램은 합치고 웹은 아직 없을 때만
        old = json.loads(asked["items"])

        def merged(own, kind):
            have = {name for name, _ in own}
            extra = [(name, path) for k, name, path in old if k == kind and name not in have]
            return tuple(sorted([*own, *extra], key=lambda item: item[0]))

        own = {app for app, _ in programs}
        used |= {name for k, name, _ in old if k == "used" and name not in own}
        files = merged(files, "file")
        programs = merged(merged(programs, "program"), "used")
        web = web or tuple((url, app) for k, url, app in old if k == "web")
    return Environment(files, programs, lms, web, sound, tuple(sorted(used)))


def _used_programs(store, key, until, interval_sec) -> set:
    """최근 작업 구간 3번의 10% 이상이고 2분 이상 맨 앞이었던 프로그램. 파일 틱은 세지 않는다."""
    sessions, total, front, later = 1, 0, Counter(), None
    for row in reversed(store.task_front_ticks(key, until)):
        ts = from_text(row["ts"])
        if later and (later - ts).total_seconds() > SESSION_GAP_SEC:
            sessions += 1
            if sessions > USED_SESSIONS:
                break
        later = ts
        total += 1
        app = (row["app"] or "").lower()
        if app and not row["file"] and app not in _NOT_PROGRAMS:
            front[app] += 1
    return {app for app, count in front.items()
            if count >= USED_SHARE * total and count * interval_sec >= USED_MIN_SEC}


def _session_bounds(store, key, until):
    """마지막 작업 구간의 (시작, 끝). 30분 넘게 끊기면 다른 구간. 없으면 None."""
    ticks = store.task_ticks(key, until)
    if not ticks:
        return None
    start = end = from_text(ticks[-1])
    for text in reversed(ticks[:-1]):
        ts = from_text(text)
        if (start - ts).total_seconds() > SESSION_GAP_SEC:
            break
        start = ts
    return start, end


def _session_tabs(store, key, bounds) -> list[dict]:
    """구간에 걸친, 주소를 찾은 탭."""
    start, end = bounds
    return [row for row in store.web_tabs(key) if row["url"]
            and from_text(row["first_ts"]) <= end and from_text(row["last_ts"]) >= start]


def _web_tabs(store, key, until, interval_sec, lms_url):
    """1분 이상 앞에 둔 주소를 오래 본 순으로 5개, 1분 이상 소리 낸 주소 1개."""
    bounds = _session_bounds(store, key, until)
    if bounds is None:
        return (), None
    lms_item = canonical(clean_url(lms_url)) if lms_url else None
    front, sound, apps, same_list = Counter(), Counter(), {}, {}
    for row in sorted(_session_tabs(store, key, bounds), key=lambda r: r["last_ts"]):
        url = canonical(row["url"])
        parts = urlsplit(url)
        playlist = (parse_qs(parts.query).get("list")
                    if (parts.hostname or "").endswith("youtube.com") else None)
        group = ("list", playlist[0]) if playlist else ("url", url)
        same_list[group] = url  # 같은 플레이리스트는 최근 것 하나만
        apps[group] = row["app"]
        (front if row["kind"] == "front" else sound)[group] += row["ticks"]

    def enough(counter):
        return [g for g, ticks in counter.most_common()
                if ticks * interval_sec >= TAB_MIN_SEC and same_list[g] != lms_item]

    chosen = enough(front)[:MAX_FRONT_TABS]
    loudest = enough(sound)[:1]
    chosen += [g for g in loudest if g not in chosen]
    return (tuple((same_list[g], apps[g]) for g in chosen),
            same_list[loudest[0]] if loudest else None)


def last_session(store, key, now) -> list[tuple[str, str]]:
    """그 과제의 마지막 작업 구간에 열려 있던 항목 전부."""
    bounds = _session_bounds(store, key, now)
    if bounds is None:
        return []
    start, end = bounds
    items = Counter(("file", s["file_name"]) if s["file_name"] else ("program", s["app"])
                    for s in store.spans_between(start, end))
    items.update(("web", canonical(r["url"])) for r in _session_tabs(store, key, bounds))
    return sorted(items)
