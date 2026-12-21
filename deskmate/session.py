""""시작"한 일의 유지와 종료와 파일 연결. 상태는 state 테이블에 두어 재시작에도 남는다."""
import json
from datetime import timedelta

from .classify import FLOW, context, classify, is_messenger, named_todos
from .models import AWAY, OWN, Activity
from .privacy import has_excluded_word
from .store import from_text, observed, to_text
from .todos import TEMP, list_todos
from .windows import file_name

BREAK_LIMIT_SEC = 600  # 휴식과 자리 비움과 꺼짐이 이보다 길면 끝
AUTO_AFTER_SEC = 300  # 확실한 규칙으로 한 할 일이 이보다 길게 이어지면 자동 시작
AUTO_SKIP_SEC = 60  # 이어지는 구간에 이만큼까지는 다른 화면이 끼어도 된다
BLOCK = timedelta(minutes=30)  # "끝내기" 뒤 자동 시작하지 않는 시간
UNBLOCK_AFTER_SEC = 300  # 그 할 일이 아닌 것이 이보다 길게 이어지면 막힘을 푼다
SURE_RULES = (3, 6)  # 제목에 할 일 이름, 연결된 파일
ACTING_LEVELS = ("normal", "strict")  # 틀려도 손해 없는 일은 묻지 않고 하는 관리 정도
ACTING_AFTER_SEC = 60  # 그때의 자동 시작


def acting(store) -> bool:
    return store.get_setting("level") in ACTING_LEVELS


def notice(store) -> dict:
    """마지막으로 자동으로 켠 것. 없으면 {}."""
    return _load(store, "auto_notice")


def set_notice(store, value):
    store.set_state("auto_notice", json.dumps(value, ensure_ascii=False) if value else "")


def _noticed(store, key) -> dict:
    """지금 하는 일이 자동으로 켠 것이면 그 표시."""
    found = notice(store)
    mine = found.get("key") == key and found.get("since") == store.get_state("session_since")
    return found if mine else {}


def start(store, key, now):
    with store.locked():
        for name, value in (("session_key", key), ("session_since", to_text(now)),
                            ("session_last", to_text(now)), ("session_break", ""),
                            ("session_auto", ""), ("auto_run", "")):
            store.set_state(name, value)
        blocks = _load(store, "auto_blocks")
        if blocks.pop(key, None):
            store.set_state("auto_blocks", json.dumps(blocks))


def stop(store, now=None, interval_sec=0):
    """하던 일을 끝낸다. 완료 표시는 하지 않는다."""
    with store.locked():
        key = current(store)
        if key and now:  # {key: [막는 끝, 그 할 일을 마지막으로 본 시각]}
            blocks = _load(store, "auto_blocks")
            last = now - timedelta(seconds=interval_sec)
            blocks[key] = [to_text(now + BLOCK), to_text(last)]
            store.set_state("auto_blocks", json.dumps(blocks))
        for name in ("session_key", "session_break", "session_auto", "auto_run"):
            store.set_state(name, "")


CANCEL_SEC = 300  # 시작하고 이 안에는 [취소]


def cancelable(store, now) -> str | None:
    """[취소]를 보일 할 일 key. 시작 5분 안이고 DeskMate 가 열었거나 자동으로 켠 것만."""
    key, since = current(store), store.get_state("session_since")
    if not key or not since or not 0 <= (now - from_text(since)).total_seconds() < CANCEL_SEC:
        return None
    began = from_text(since)
    if _noticed(store, key):
        return key
    return key if any(r["todo_key"] == key and from_text(r["ts"]) >= began
                      for r in store.launches()) else None


def cancel(store, now, interval_sec) -> bool:
    """시작을 없던 일로. 열어 둔 창은 그대로 둔다."""
    with store.locked():
        key = cancelable(store, now)
        if key is None:
            return False
        since = from_text(store.get_state("session_since"))
        auto = _noticed(store, key)
        stop(store, now, interval_sec)  # 바로 다시 자동 시작하지 않게 막는다
        store.cancel_start(key, since, now)
        from .coach import todo_key_of  # coach 가 session 을 쓰므로 여기서 가져온다
        for row in store.suggestions():  # 시작으로 수락한 제안에는 "수락 후 취소" 표시
            if (row["reaction"] == "accept" and row["via"] in ("button", "start")
                    and row["reaction_ts"] and from_text(row["reaction_ts"]) >= since
                    and todo_key_of(store, row["kind"], row["target"]) == key):
                store.mark_suggestion_cancelled(row["id"], now)
        if auto.get("suggestion"):
            drop_suggestion(store, auto["suggestion"], now)
        if auto:
            set_notice(store, None)
        reason = f"자동으로 켠 것 취소: {key}" if auto else "시작 취소"
        store.add_decision(now, observed(todo=key), "cancel_start", reason, None)
        return True


def drop_suggestion(store, number, now):
    """취소한 제안: 반응으로도 평가로도 세지 않는다."""
    store.react(number, "cancelled", now, "cancel")
    store.mark_suggestion_cancelled(number, now)


def current(store) -> str | None:
    return store.get_state("session_key") or None


def _seconds(later, earlier_text) -> float:
    return (later - from_text(earlier_text)).total_seconds()


def is_auto(store) -> bool:
    return store.get_state("session_auto") == "1"


def _load(store, name) -> dict:
    text = store.get_state(name)
    return json.loads(text) if text.startswith("{") else {}


def _blocked(blocks, cfg, ts, todo_key) -> bool:
    """"끝내기"로 막힌 할 일의 틱인지. 풀 때가 됐으면 blocks 에서 지운다."""
    if todo_key not in blocks:
        return False
    until, last = blocks[todo_key]
    if (ts >= from_text(until)
            or _seconds(ts, last) - cfg.interval_sec > UNBLOCK_AFTER_SEC):
        del blocks[todo_key]
        return False
    blocks[todo_key] = [until, to_text(ts)]
    return True


def _follow(auto, cfg, ts, todo_key, after=AUTO_AFTER_SEC):
    """확실한 틱(todo_key)이나 다른 틱(None)을 이어지는 구간에 반영한다.

    auto: {"seen": 마지막 틱, "runs": {key: [시작, 마지막 확실한 틱, 확실한 초]}}.
    자동 시작할 때가 됐으면 (key, 시작).
    """
    if auto.get("seen") and _seconds(ts, auto["seen"]) > 3 * cfg.interval_sec:
        auto["runs"] = {}  # 일시정지나 기록기 꺼짐
    auto["seen"] = to_text(ts)
    runs = auto["runs"] = {
        k: r for k, r in auto.get("runs", {}).items()
        if _seconds(ts, r[1]) - cfg.interval_sec <= AUTO_SKIP_SEC}
    if todo_key is None:
        return None
    since, _, seconds = runs.get(todo_key, (to_text(ts), None, 0))
    runs[todo_key] = [since, to_text(ts), seconds + cfg.interval_sec]
    if runs[todo_key][2] > after:
        return todo_key, since
    return None


def _hold(auto, blocks, ts):
    """건너뛰는 틱만큼 이어지는 구간과 막힘의 마지막 시각을 민다."""
    if not auto.get("seen"):
        return
    passed = ts - from_text(auto["seen"])
    auto["seen"] = to_text(ts)
    for run in auto.get("runs", {}).values():
        run[1] = to_text(from_text(run[1]) + passed)
    for block in blocks.values():
        block[1] = to_text(from_text(block[1]) + passed)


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
        auto = _load(store, "auto_run")
        blocks = _load(store, "auto_blocks")
        auto_started = False
        after = ACTING_AFTER_SEC if acting(store) else AUTO_AFTER_SEC

        activities = []
        span = timedelta(seconds=cfg.idle_away_sec + cfg.idle_threshold_sec)
        history = (store.records_between(records[0].ts - max(span, FLOW), records[-1].ts)
                   if records else [])
        for record in records:
            # 시작을 누르기 전의 빈칸 채우기 행은 시작한 일과 상관없다.
            if record.reason == OWN and record.presence != AWAY:
                # DeskMate 화면: 분류하지 않고 하던 일, 휴식, 이어지는 구간을 그대로 둔다.
                activities.append(Activity(record.ts, None, None, 1))
                if key and record.ts >= from_text(since):
                    last = to_text(record.ts)
                else:
                    _hold(auto, blocks, record.ts)
                continue
            active = key if key and record.ts >= from_text(since) else None
            if active and _seconds(record.ts, last) - cfg.interval_sec > BREAK_LIMIT_SEC:
                key = active = None  # 일시정지나 기록기 꺼짐
            name = name_of(record.app, record.title) if record.title else None
            flow, after_game = ((None, False) if record.presence == AWAY
                                else context(history, cfg, record.ts))
            result = classify(record.app, record.title, record.presence, todos, cfg,
                              started=active, links=links, file=name, flow=flow,
                              after_game=after_game)
            activities.append(Activity(
                record.ts, result.category, result.todo_key, result.rule, name))
            blocked = _blocked(blocks, cfg, record.ts, result.todo_key)
            if not active:
                if key:  # 시작을 누르기 전의 빈칸 채우기 행
                    auto = {}
                    continue
                sure = (not blocked and result.rule in SURE_RULES
                        and result.todo_key in open_keys)
                found = _follow(auto, cfg, record.ts, result.todo_key if sure else None, after)
                if found:
                    key, since = found
                    last, break_start, auto = to_text(record.ts), "", {}
                    auto_started = True
                    store.add_decision(record.ts, observed(todo=key), "auto_start",
                                       f"{after // 60}분 넘게 같은 할 일로 분류됨", None)
                continue
            auto = {}
            last = to_text(record.ts)
            if result.rule in (2, 4, 9) or (
                    result.category is not None and result.rule != 3
                    and is_messenger(record.app, cfg)):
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
                            ("session_break", break_start if key else ""),
                            ("auto_run", json.dumps(auto) if auto else ""),
                            ("auto_blocks", json.dumps(blocks))):
            store.set_state(name, value)
        if auto_started:
            store.set_state("session_since", since)
            store.set_state("session_auto", "1")
            if after == ACTING_AFTER_SEC:  # 알림은 coach 가 보낸다
                title = next(t.title for t in todos if t.key == key)
                if has_excluded_word(title, cfg.exclude_words):
                    title = "할 일"
                set_notice(store, {"name": title, "target": key, "key": key, "since": since,
                                   "ts": to_text(records[-1].ts), "announced": False})
        return activities
