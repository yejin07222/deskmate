""""시작"한 일의 유지·종료와 파일 연결. 상태는 state 테이블에 두어 재시작에도 남는다."""
from .classify import classify, named_todos
from .models import AWAY, Activity
from .store import from_text, to_text
from .todos import TEMP, list_todos
from .windows import file_name

BREAK_LIMIT_SEC = 600  # 휴식·자리 비움·꺼짐이 이보다 길면 끝


def start(store, key, now):
    with store.locked():
        for name, value in (("session_key", key), ("session_since", to_text(now)),
                            ("session_last", to_text(now)), ("session_break", "")):
            store.set_state(name, value)


def stop(store):
    """하던 일을 끝낸다. 완료 표시는 하지 않는다."""
    with store.locked():
        for name in ("session_key", "session_break"):
            store.set_state(name, "")


def current(store) -> str | None:
    return store.get_state("session_key") or None


def _seconds(later, earlier_text) -> float:
    return (later - from_text(earlier_text)).total_seconds()


def process(store, cfg, records, name_of=lambda app, title: file_name(title)) -> list[Activity]:
    """기록(시간 순)을 분류해 저장한다. 시작한 일의 상태도 함께 갱신한다."""
    with store.locked():
        todos = list_todos(store, include_done=True,
                           now=records[-1].ts if records else None)
        temps = {t.key for t in todos if t.kind == TEMP}
        # 끝난 임시 할 일의 제목은 창 제목과 비교하지 않는다.
        todos = [t for t in todos if not (t.kind == TEMP and t.done)]
        open_keys = {t.key for t in todos if not t.done}
        links = store.task_files()
        key = current(store)
        since = store.get_state("session_since")
        last = store.get_state("session_last")
        break_start = store.get_state("session_break")
        if key not in open_keys:
            key = None

        activities = []
        for record in records:
            # 시작을 누르기 전의 빈칸 채우기 행은 시작한 일과 상관없다.
            active = key if key and record.ts >= from_text(since) else None
            if active and _seconds(record.ts, last) - cfg.interval_sec > BREAK_LIMIT_SEC:
                key = active = None  # 일시정지나 기록기 꺼짐
            name = name_of(record.app, record.title) if record.title else None
            result = classify(record.app, record.title, record.presence, todos, cfg,
                              started=active, links=links, file=name)
            activities.append(Activity(
                record.ts, result.category, result.todo_key, result.rule, name))
            if not active:
                continue
            last = to_text(record.ts)
            if result.rule in (2, 4):
                break_start = break_start or to_text(record.ts)
                if _seconds(record.ts, break_start) + cfg.interval_sec > BREAK_LIMIT_SEC:
                    key = None
            elif result.rule == 3 and result.todo_key != active:
                key = None
            elif result.category is not None:
                break_start = ""
                if (result.todo_key == active and name and record.presence != AWAY
                        and active not in temps
                        and all(t.key == active for t in named_todos(name, todos))):
                    store.link_file(active, name, record.ts)
                    links.setdefault(name, set()).add(active)

        store.add_activities(activities)
        for name, value in (("session_key", key or ""), ("session_last", last),
                            ("session_break", break_start if key else "")):
            store.set_state(name, value)
        return activities
