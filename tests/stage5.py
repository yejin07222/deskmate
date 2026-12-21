"""5단계 테스트 도구. 가짜 시계, 과목, 과제, 알림, 실행기, LMS 응답만 쓴다.

테스트가 정하는 약속 (구현은 여기에 맞춘다):

설정
- Config.work_hours, class_times: 문자열 튜플. alerts_per_hour_quiet/normal/strict: 정수

decide (순수)
- 행동 "none" | "notify" | "ask" | "open", 정도 "quiet" | "normal" | "strict"
- 종류 "risk" | "next" | "rest" | "routine" | "resume"
- Context(now, cfg, level, todos, spent={key: 초}, category, presence, hand_study, rest_sec,
  started_at, excluded, paused, quiet_until, past, routines, doing={(종류, 값)},
  resume=(key, 쉰 초) | None)
- Past(ts, kind, situation, target, action, reaction, reaction_ts, delivery)
- situation(kind, 시각, target) -> str
- choose(Context) -> .action .kind .target .reason  (안 하면 action="none")
- 반복 일의 target 은 "routine:<id>", routines 는 routines 테이블 행 dict
- at_risk(todo, 쓴 초, now, cfg) -> bool

routine
- update(store, cfg, now), answer(store, id, yes, now), stop(store, id, now)
- routines 행: kind "todo"|"file"|"site"|"program", unit "daily"|"weekdays"|"weekly",
  weekday 월=0 (weekly 만), minute 자정부터 분, answer 1|0|NULL, active 1|0.
  "아니다"는 행을 지우지 않고 answer=0 (다시 안 나오고 지표에 센다)

coach
- Coach(store, cfg, clock, notify=(문구), opener, list_windows=() -> 창, lms=CanvasClient|None,
  enabled=() -> bool).tick()  : 몇 번 불러도 1분에 한 번만 판단. 부른 스레드에서 끝난다.
- react(store, cfg, id, 버튼, now, open_windows, opener) -> bool
  버튼 "start" | "later" | "rest" | "study" | "stop"
- level(store) -> str, set_level(store, 정도)
- 반응 "accept" | "later" | "refuse" | "correct" | "ignore", 전달 성공은 delivery="sent"

recorder
- Recorder(..., coach=Coach): 틱마다 coach.tick(), 이어하기는 coach 를 거친다 (워커 스레드 가능)
- 첫 틱과 날짜가 바뀐 틱에 routine.update(store, cfg, now) (워커 스레드 가능)

lms_sync
- refresh_course(client, store, course_id): 그 과목 과제만 다시 읽는다. 실패하면 CanvasError

web
- POST /react (token, id, button), /level (token, level), /routine (token, id, answer=yes|no|stop)

intervention_metrics
- routine_accuracy(store) -> {"answered", "yes", "enough", "ratio"}
- suggestion_outcomes(store) -> {"total", "accept", "later", "ignore", "refuse", "correct",
  "enough", "passed", "first10", "last10"}  (first10/last10 은 무시+거절 비율)
"""
from datetime import timedelta

from conftest import T0, make_config
from lms_fakes import insert, query

WORK_ALL_DAY = ("09:00-23:00",)


def at(hour, minute=0, day=0):
    """T0(2026-12-02 수) 기준 day 일 뒤의 시각."""
    return T0.replace(hour=hour, minute=minute) + timedelta(days=day)


def config(data_dir, **overrides):
    overrides.setdefault("work_hours", WORK_ALL_DAY)
    overrides.setdefault("class_times", ())
    return make_config(data_dir, **overrides)


def todo(key="my:1", title="가짜 보고서 작성", due=at(23, day=8), **values):
    from deskmate.todos import Todo

    values = {"course": None, "kind": "task", "done": False, **values}
    return Todo(key=key, title=title, due=due, **values)


def routine_row(id=1, **values):
    return {"id": id, "kind": "program", "value": "fakeapp.exe", "unit": "daily",
            "weekday": None, "minute": 600, "duration_min": 30, "days": 3,
            "found_ts": at(9, day=-1).isoformat(), "answer": 1,
            "answered_ts": at(9, day=-1).isoformat(), "active": 1, **values}


def seed_activity(store, end, minutes, category="rest", todo_key=None, app="whale.exe",
                  title="가짜 영상 - Whale", presence="active", file=None):
    """end 직전 minutes 분 동안의 기록과 분류를 5초 간격으로 넣는다."""
    from deskmate.models import Activity, Record

    times = [end - timedelta(seconds=5 * i) for i in range(int(minutes * 12), 0, -1)]
    store.insert_records([Record(t, app, title, presence, "input") for t in times])
    store.add_activities([Activity(t, category, todo_key, 8, file) for t in times])


class Alerts:
    def __init__(self, failing=False):
        self.sent = []
        self.failing = failing

    def __call__(self, message):
        if self.failing:
            raise OSError("가짜 전송 실패")
        self.sent.append(message)


def rows(data_dir, table, columns="*"):
    return query(data_dir, f"SELECT {columns} FROM {table} ORDER BY rowid")


def seed_suggestion(data_dir, id, ts, kind="next", reaction=None, delivery="sent",
                    target="my:1", action="ask"):
    insert(data_dir, "suggestions", id=id, ts=ts.isoformat(), kind=kind, situation=kind,
           target=target, action=action, level="normal", message="가짜 문구",
           delivery=delivery, reaction=reaction,
           reaction_ts=ts.isoformat() if reaction else None, via=None, launch_id=None)


def seed_routine(data_dir, id=1, **values):
    insert(data_dir, "routines", **routine_row(id, **{"answer": None, "answered_ts": None,
                                                      **values}))
