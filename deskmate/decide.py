"""지금 개입할지 정하는 순수 판단 (요구사항 32, 34~37, 48, 49, 52).

저장소나 화면을 읽지 않는다. 필요한 것은 모두 Context 로 받는다.
"""
import json
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from .classify import REST, STUDY, TASK
from .config import parse_class, parse_span
from .models import AWAY

NONE, NOTIFY, ASK, OPEN = "none", "notify", "ask", "open"
QUIET, NORMAL, STRICT = "quiet", "normal", "strict"
LEVELS = (QUIET, NORMAL, STRICT)
LESS, BASE, MORE = "less", "base", "more"

TASK_NEED_SEC, MIN_NEED_SEC = 2 * 3600, 30 * 60  # 마감 위험 (임시)
RISK_LOOKAHEAD_DAYS = 60
PENDING = timedelta(minutes=15)  # 이 안에는 답을 기다린다
LATER = timedelta(minutes=30)
ROUTINE_WINDOW_MIN = 15
STARTED_PLANNED = timedelta(hours=1)
NEXT_GAP = timedelta(hours=1)
RISK_HOURS = {LESS: 6, BASE: 3, MORE: 2}
NEXT_PER_DAY = {LESS: 1, BASE: 2, MORE: 2}
REST_MIN = {LESS: 30, BASE: 15, MORE: 10}
RESUME_MIN = {LESS: 10, BASE: 5, MORE: 5}


@dataclass(frozen=True)
class Past:
    ts: datetime
    kind: str
    situation: str
    target: str | None
    action: str
    reaction: str | None
    reaction_ts: datetime | None
    delivery: str


@dataclass(frozen=True)
class Context:
    now: datetime
    cfg: object
    level: str = QUIET
    todos: tuple = ()
    spent: dict = field(default_factory=dict)  # {할 일 key: 이미 쓴 초}
    category: str | None = None
    presence: str = "active"
    hand_study: bool = False
    rest_sec: float = 0
    started_at: datetime | None = None
    excluded: bool = False
    paused: bool = False
    quiet_until: datetime | None = None
    past: tuple = ()
    routines: tuple = ()
    auto: frozenset = frozenset()  # 자동으로 켜는 반복 일 id (묻지 않는다)
    doing: frozenset = frozenset()  # {(종류, 값)}
    resume: tuple | None = None  # (할 일 key, 쉰 초)
    ask: tuple | None = None  # 애매한 지금 화면 (프로그램, 정리한 제목, 추측)
    held: frozenset = frozenset()  # LLM 검토가 막아 보류 중인 (종류, 대상)


@dataclass(frozen=True)
class Choice:
    action: str
    kind: str | None = None
    target: str | None = None
    situation: str = ""
    reason: str = ""  # 제목 없이 쓴다
    requested: bool = False  # 내가 "30분 뒤에"로 요청한 재알림


def situation(kind, ts, target) -> str:
    """종류 + 시간대. 반복 일은 후보별."""
    if kind == "routine":
        return target
    slot = ("night", "morning", "afternoon", "evening")[ts.hour // 6]
    return f"{kind}:{slot}"


def _minute(ts) -> int:
    return ts.hour * 60 + ts.minute


def _classes(cfg, day):
    return [(start, end) for weekday, start, end in map(parse_class, cfg.class_times)
            if weekday == day.weekday()]


def in_class(now, cfg) -> bool:
    return any(start <= _minute(now) < end for start, end in _classes(cfg, now))


def in_work_hours(now, cfg) -> bool:
    return any(start <= _minute(now) < end for start, end in map(parse_span, cfg.work_hours))


def _free_seconds(now, until, cfg) -> float:
    """now~until 사이의 작업 시간대(수업 시간 제외)."""
    total = 0.0
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day = midnight
    while day < until and (day - midnight).days <= RISK_LOOKAHEAD_DAYS:
        free = set()
        for start, end in map(parse_span, cfg.work_hours):
            free.update(range(start, end))
        for start, end in _classes(cfg, day):
            free.difference_update(range(start, end))
        for minute in free:
            begin = day + timedelta(minutes=minute)
            overlap = min(begin + timedelta(minutes=1), until) - max(begin, now)
            total += max(0.0, overlap.total_seconds())
        if total >= TASK_NEED_SEC:  # 필요한 최대 시간을 넘으면 더 셀 것이 없다
            break
        day += timedelta(days=1)
    return total


def at_risk(todo, spent_sec, now, cfg) -> bool:
    if todo.due is None or todo.due <= now:
        return False
    need = max(MIN_NEED_SEC, TASK_NEED_SEC - spent_sec)
    return _free_seconds(now, todo.due, cfg) < need


def _delivered(ctx, kind):
    return sorted((p for p in ctx.past
                   if p.kind == kind and p.delivery == "sent" and p.reaction), key=lambda p: p.ts)


def tendency(ctx, kind, target) -> str:
    """최근 반응 5개의 수락 비율로 덜, 기본, 더."""
    here = situation(kind, ctx.now, target)
    answered = [p for p in _delivered(ctx, kind) if p.reaction not in ("later", "cancelled")]
    recent = [p for p in answered if p.situation == here][-5:]
    if len(recent) < 3:
        recent = answered[-5:]
    if len(recent) < 3:
        return BASE
    ratio = sum(p.reaction == "accept" for p in recent) / len(recent)
    return LESS if ratio <= 0.2 else MORE if ratio >= 0.6 else BASE


def _accepted_twice(ctx, kind, target=None) -> bool:
    last = [p for p in _delivered(ctx, kind)
            if (target is None or p.target == target) and p.reaction != "cancelled"][-2:]
    return len(last) == 2 and all(p.reaction == "accept" for p in last)


def _history(ctx, kind, target):
    """같은 제안의 지난 기록. 긴 휴식은 대상을 가리지 않는다."""
    return sorted((p for p in ctx.past
                   if p.kind == kind and (kind == "rest" or p.target == target)),
                  key=lambda p: p.ts)


def _pending(ctx, history) -> bool:
    return any(p.reaction is None and ctx.now - p.ts < PENDING for p in history)


def _later(ctx, history) -> str | None:
    """마지막 반응이 "30분 뒤에"이면 "wait"(아직) 또는 "due"(다시 보낼 때)."""
    if not history or history[-1].reaction != "later" or history[-1].reaction_ts is None:
        return None
    pressed = history[-1].reaction_ts
    if ctx.now - pressed < LATER:
        return "wait"
    return "due" if pressed.date() == ctx.now.date() else None


def _open_todo(todo) -> bool:
    return not todo.done and not todo.submitted


def _usable(ctx):
    """마감 전의 할 일, 가까운 순."""
    return sorted((t for t in ctx.todos if _open_todo(t) and t.kind != "event"
                   and t.due is not None and t.due > ctx.now), key=lambda t: (t.due, t.key))


def _choice(ctx, action, kind, target, reason, later=None) -> Choice:
    return Choice(action, kind, target, situation(kind, ctx.now, target), reason, later == "due")


def _held(ctx, kind, target, later) -> bool:
    return later != "due" and (kind, target) in ctx.held


def _risk(ctx):
    for todo in _usable(ctx):
        history = _history(ctx, "risk", todo.key)
        later = _later(ctx, history)
        if later == "wait" or _pending(ctx, history):
            continue
        hours = RISK_HOURS[tendency(ctx, "risk", todo.key)]
        if later != "due" and history and ctx.now - history[-1].ts < timedelta(hours=hours):
            continue
        if at_risk(todo, ctx.spent.get(todo.key, 0), ctx.now, ctx.cfg):
            return _choice(ctx, NOTIFY, "risk", todo.key, f"마감 위험: {todo.key}", later)


def _routine_day(row, day) -> bool:
    if row["unit"] == "daily":
        return True
    if row["unit"] == "weekdays":
        return day.weekday() < 5
    return row["weekday"] == day.weekday()


def due_now(row, now) -> bool:
    """확인한 반복 일의 시각이 지금인지."""
    return (row["answer"] == 1 and bool(row["active"]) and _routine_day(row, now)
            and 0 <= (_minute(now) - row["minute"]) % 1440 < ROUTINE_WINDOW_MIN)


def _skip_this_time(ctx, row, history) -> bool:
    """"덜"이면 한 번 건너 한 번: 지난번에 물었으면 이번은 쉰다."""
    for back in range(1, 8):
        day = ctx.now - timedelta(days=back)
        if _routine_day(row, day):
            return any(p.ts.date() == day.date() for p in history)
    return False


def _routine(ctx):
    for row in ctx.routines:
        if row["answer"] != 1 or not row["active"] or (row["kind"], row["value"]) in ctx.doing:
            continue
        if row["id"] in ctx.auto:
            continue
        target = f"routine:{row['id']}"
        history = _history(ctx, "routine", target)
        later = _later(ctx, history)
        if later == "wait" or _pending(ctx, history) or not _routine_day(row, ctx.now):
            continue
        if _held(ctx, "routine", target, later):
            continue
        if later == "due":
            if ctx.now - history[-1].reaction_ts > LATER + timedelta(minutes=ROUTINE_WINDOW_MIN):
                continue
        else:
            if not 0 <= (_minute(ctx.now) - row["minute"]) % 1440 < ROUTINE_WINDOW_MIN:
                continue
            if any(p.ts.date() == ctx.now.date() for p in history):
                continue
            if (tendency(ctx, "routine", target) == LESS
                    and _skip_this_time(ctx, row, history)):
                continue
        opens = ctx.level == STRICT and _accepted_twice(ctx, "routine", target)
        return _choice(ctx, OPEN if opens else ASK, "routine", target, f"반복 일 시간: {target}",
                       later)


def _next(ctx):
    if ctx.level == QUIET or not in_work_hours(ctx.now, ctx.cfg):
        return None
    todos = _usable(ctx)
    if not todos:
        return None
    key = todos[0].key
    history = _history(ctx, "next", key)
    later = _later(ctx, history)
    if later == "wait" or _pending(ctx, history) or _held(ctx, "next", key, later):
        return None
    today = sum(p.ts.date() == ctx.now.date() for p in history)
    if today >= NEXT_PER_DAY[tendency(ctx, "next", key)]:
        return None
    if later != "due" and history and ctx.now - history[-1].ts < NEXT_GAP:
        return None
    opens = ctx.level == STRICT and _accepted_twice(ctx, "next")
    return _choice(ctx, OPEN if opens else ASK, "next", key,
                   f"작업 시간대에 하는 일 없음: {key}", later)


def _planned(ctx) -> bool:
    """계획한 작업 시간 (결정 3)."""
    if in_work_hours(ctx.now, ctx.cfg) and any(map(_open_todo, ctx.todos)):
        return True
    if ctx.started_at and ctx.now - ctx.started_at <= STARTED_PLANNED:
        return True
    minute = _minute(ctx.now)
    return any(row["answer"] == 1 and row["active"] and _routine_day(row, ctx.now)
               and 0 <= (minute - row["minute"]) % 1440 <= row["duration_min"]
               for row in ctx.routines)


def _rest(ctx):
    if ctx.level != STRICT or ctx.category != REST or not _planned(ctx):
        return None
    history = _history(ctx, "rest", None)
    later = _later(ctx, history)
    if later == "wait" or _pending(ctx, history):
        return None
    minutes = REST_MIN[tendency(ctx, "rest", None)]
    if ctx.rest_sec <= minutes * 60:
        return None
    todos = _usable(ctx)
    target = todos[0].key if todos else None
    if _held(ctx, "rest", target, later):
        return None
    return _choice(ctx, NOTIFY, "rest", target,
                   f"계획한 작업 시간에 휴식 {minutes}분 초과", later)


def _resume(ctx):
    key, rested = ctx.resume
    if not any(t.key == key and _open_todo(t) for t in ctx.todos):
        return None
    history = _history(ctx, "resume", key)
    later = _later(ctx, history)
    if later == "wait" or _pending(ctx, history) or _held(ctx, "resume", key, later):
        return None
    if rested < RESUME_MIN[tendency(ctx, "resume", key)] * 60:
        return None
    return _choice(ctx, OPEN if ctx.level == STRICT else ASK, "resume", key,
                   f"쉬다 돌아옴: {key}", later)


def _blocked(ctx) -> str | None:
    """관리 정도와 무관하게 보내지 않는 이유."""
    if ctx.paused:
        return "일시정지"
    if ctx.excluded:
        return "기록 제외"
    if ctx.presence == AWAY or ctx.category == AWAY:
        return "자리 비움"
    if ctx.resume is None and (ctx.hand_study or ctx.category in (TASK, STUDY)):
        return "공부 중"
    if in_class(ctx.now, ctx.cfg):
        return "수업 시간"
    if ctx.quiet_until and ctx.now < ctx.quiet_until:
        return "조용한 시간"
    limit = getattr(ctx.cfg, f"alerts_per_hour_{ctx.level}")
    if recent_count(ctx) >= limit:
        return "한 시간 상한"
    return None


def blocked_now(ctx) -> str | None:
    """이미 고른 알림을 지금 보내면 안 되는 이유. 보내기 직전에 다시 확인할 때 쓴다."""
    return _blocked(ctx)


def recent_count(ctx) -> int:
    return sum(p.delivery == "sent" and ctx.now - p.ts < timedelta(hours=1) for p in ctx.past)


def choose(ctx) -> Choice:
    """한 번에 하나. 위험 > 반복 일 > 할 일 제안 > 긴 휴식. 돌아온 순간에는 이어하기만 본다."""
    reason = _blocked(ctx)
    if not reason:
        rules = (_resume,) if ctx.resume else (_risk, _routine, _next, _rest)
        for rule in rules:
            found = rule(ctx)
            if found:
                return found
    found = _ask(ctx)
    return found or Choice(NONE, reason=reason or "해당하는 상황 없음")


def ask_target(app, title) -> str:
    return json.dumps([app, title], ensure_ascii=False)


def _ask(ctx):
    """되묻기. 추측이 "공부"여도 보낸다. 답 대기 중, 하루 상한, 같은 제목은 안 보낸다."""
    # 추측뿐인 분류는 "공부 중"으로 막지 않는다.
    if not ctx.ask or ctx.resume or _blocked(replace(ctx, category=None)):
        return None
    app, title, guess = ctx.ask
    target = ask_target(app, title)
    asked = [p for p in ctx.past if p.kind == "classify"]
    if (_pending(ctx, ctx.past) or any(json.loads(p.target)[:2] == [app, title] for p in asked)
            or sum(p.ts.date() == ctx.now.date() for p in asked) >= ctx.cfg.ask_daily_limit):
        return None
    return _choice(ctx, ASK, "classify", target, f"애매한 분류: 추측 {guess}")
