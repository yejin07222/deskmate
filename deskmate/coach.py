"""판단을 실행하고 기록한다 (요구사항 32, 33, 35, 36, 38, 51)."""
import json
import os
import threading
from dataclasses import asdict, replace
from datetime import timedelta

from . import (autos, control, decide, environment, launcher, lms_sync, plan, resume, review,
               routine, session, study_off,
               timing)
from .classify import REST, STUDY, TASK
from .decide import ASK, NONE, OPEN
from .judge import open_todos, title_key
from .models import ACTIVE, AWAY, EXCLUDED, OWN
from .privacy import WEB_BROWSERS, has_excluded_word
from .sanitize import blocked
from .store import from_text, to_text
from .todos import list_todos
from .windows import file_name

CHECK_EVERY = timedelta(seconds=60)
ANSWER_WITHIN = decide.PENDING
VERIFY_FOR = timedelta(minutes=10)
QUIET_AFTER = timedelta(minutes=60)
USED_SEC = 60  # 바로 연 항목을 이만큼 앞에 두면 수락
BUTTONS = {"start": "accept", "later": "later", "rest": "refuse", "study": "correct",
           "stop": "refuse"}
ASK_BUTTONS = {"yes": "accept", "no": "refuse", "other": "correct"}  # 되묻기
_QUESTIONS = {STUDY: "공부 중인가요?", REST: "쉬는 중인가요?"}


def level(store) -> str:
    return store.get_setting("level", decide.QUIET)


def set_level(store, value):
    if value not in decide.LEVELS:
        raise ValueError(f"알 수 없는 관리 정도: {value}")
    store.set_setting("level", value)


def quiet_until(store):
    text = store.get_state("quiet_until")
    return from_text(text) if text else None


def todos_for(store, cfg) -> list:
    """알림에 쓸 수 있는 할 일. 면제 과제와 제외 단어가 든 것은 뺀다."""
    excused = {f"lms:{a['id']}" for a in store.visible_assignments() if a["excused"]}
    return [t for t in list_todos(store, include_done=True)
            if t.key not in excused
            and not any(has_excluded_word(text, cfg.exclude_words)
                        for text in (t.title, t.course))]


def routines_for(store, cfg) -> list:
    finished = {t.key for t in list_todos(store, include_done=True) if t.done or t.submitted}
    return [r for r in store.routines() if routine.allowed(store, cfg, r)
            and not (r["kind"] == "todo" and r["value"] in finished)]


def todo_key_of(store, kind, target) -> str | None:
    """제안이 가리키는 할 일 key. 할 일이 아니면 None."""
    if kind == "classify":
        return None
    if kind != "routine":
        return target
    row = _routine_of(store, target)
    return row["value"] if row and row["kind"] == "todo" else None


def _routine_of(store, target):
    return next((r for r in store.routines() if f"routine:{r['id']}" == target), None)


def open_suggestions(store, now) -> list[dict]:
    """아직 답할 수 있는 제안, 최근 것부터. 그사이 제출과 완료한 과제는 뺀다."""
    usable = {t.key for t in list_todos(store, include_done=True)
              if not t.done and not t.submitted}
    usable -= {f"lms:{a['id']}" for a in store.visible_assignments() if a["excused"]}
    found = []
    for row in store.suggestions(unanswered=True):
        if now - from_text(row["ts"]) >= ANSWER_WITHIN:
            continue
        key = todo_key_of(store, row["kind"], row["target"])
        if key is None or key in usable:
            found.append(row)
    return found[::-1]


def accept_by_start(store, key, now):
    """버튼 대신 목록의 "시작"을 눌렀다."""
    for row in open_suggestions(store, now):
        if todo_key_of(store, row["kind"], row["target"]) == key:
            store.react(row["id"], "accept", now, "start")


def _open_routine(store, cfg, row, now, open_windows, opener, playing=()) -> int | None:
    """반복 일의 대상을 연다. 할 일이면 열기 기록 번호."""
    kind, value = row["kind"], row["value"]
    if kind == "todo":
        return launcher.launch(store, cfg, value, now, open_windows, opener,
                               source="routine", playing=playing)
    launcher.open_one(store, cfg, kind, value, open_windows, opener)
    return None


def _running(store, cfg, row, windows) -> bool:
    """반복 일의 대상이 이미 켜져 있는지. 사이트는 브라우저만 켜므로 브라우저를 본다."""
    kind, value = row["kind"], row["value"]
    opened = launcher.open_items(cfg, windows)
    if kind == "site":
        return bool(opened[1] & set(WEB_BROWSERS))
    if kind == "todo":
        env = environment.build(store, value, interval_sec=cfg.interval_sec)
        targets = [item for item, _ in launcher.targets(store, cfg, env, value)]
        return session.current(store) == value or (
            bool(targets) and all(launcher.is_open(item, opened) for item in targets))
    return launcher.is_open((kind, value.lower() if kind == "program" else value), opened)


def _open_target(store, cfg, kind, target, now, open_windows, opener, playing=(), guess=None):
    if kind == "routine":
        row = _routine_of(store, target)
        return row and _open_routine(store, cfg, row, now, open_windows, opener, playing)
    if kind == "resume":
        return resume.accept(store, cfg, target, now, open_windows, opener)
    if target is None:
        return None
    return launcher.launch(store, cfg, target, now, open_windows, opener,
                           source="suggestion", guess=guess and (lambda env: guess(target, env)), playing=playing)


def _correct_break(store, cfg, until, now):
    """제안 때의 휴식 구간(지금까지 이어진 것 포함)을 공부로 고친다."""
    rows = store.activity_between(until - timedelta(hours=12), now)
    last = next((i for i in range(len(rows) - 1, -1, -1)
                 if rows[i].category == REST and rows[i].ts <= until), None)
    if last is None:
        return
    first = end = last
    while first > 0 and rows[first - 1].category == REST:
        first -= 1
    while end + 1 < len(rows) and rows[end + 1].category == REST:
        end += 1
    store.set_category(rows[first].ts, rows[end].ts, STUDY)
    # 그 구간의 애매했던 제목들은 다음에도 "공부"다.
    for key, row in _titles(store, cfg, rows[first].ts, rows[end].ts):
        if row["vague"]:
            store.save_title_answer(*key, STUDY, None, now)


def _titles(store, cfg, start, end):
    """구간의 (제목 키, 틱 행). 제외 대상은 뺀다."""
    for row in store.judged_between(start, end):
        if row["title"] and not blocked(cfg, row["app"], row["title"]):
            yield title_key(row["app"], row["title"]), row


def _answer_ask(store, cfg, row, button, choice, now) -> bool:
    """되묻기 답을 그 제목에 기억하고 해당 구간에 반영한다."""
    app, title, guess, since = json.loads(row["target"])
    category, todo_key = None, None  # "아니다": 규칙 결과를 둔다
    if button == "yes":
        category = guess
    elif button == "other":
        if choice in (STUDY, REST):
            category = choice
        elif any(t.key == choice for t in open_todos(store, now)):
            category, todo_key = TASK, choice
        else:
            return False
    if not store.react(row["id"], ASK_BUTTONS[button], now, "button"):
        return False
    store.save_title_answer(app, title, category, todo_key, now)
    if category:
        times = [r["ts"] for key, r in _titles(store, cfg, from_text(since), now)
                 if key == (app, title) and r["vague"]]
        store.set_judged(times, category, todo_key, "answer")
    return True


def react(store, cfg, number, button, now, open_windows, opener, playing=(),
          choice=None, guess=None) -> bool:
    """버튼 하나. 없거나 만료됐거나 이미 답한 제안이면 False."""
    row = next((r for r in open_suggestions(store, now) if r["id"] == number), None)
    if row is None:
        return False
    asking = row["kind"] == "classify"
    if button not in (ASK_BUTTONS if asking else BUTTONS):
        return False
    if asking:
        return _answer_ask(store, cfg, row, button, choice, now)
    # 먼저 답을 남겨, 두 번 눌러도 한 번만 동작한다.
    if not store.react(number, BUTTONS[button], now, "button"):
        return False
    if button == "start":
        launched = _open_target(store, cfg, row["kind"], row["target"], now, open_windows,
                                opener, playing, guess)
        if launched:
            store.set_suggestion_launch(number, launched)
    elif button == "stop":
        tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        store.set_state("quiet_until", to_text(tomorrow))
    elif button in ("rest", "study"):
        store.set_state("quiet_until", to_text(now + QUIET_AFTER))
        if button == "study":
            _correct_break(store, cfg, from_text(row["ts"]), now)
    return True


def _seen(context) -> str:
    """결정 기록에 남기는 그때의 상태."""
    return json.dumps({"category": context.category, "presence": context.presence,
                       "rest_min": int(context.rest_sec // 60), "level": context.level,
                       "recent_alerts": decide.recent_count(context),
                       "hand_study": context.hand_study})


class Coach:
    """lms 가 None 이면 LMS 과제는 확인할 수 없어 보내지 않는다."""

    def __init__(self, store, cfg, clock, notify, opener, list_windows=lambda: (), lms=None,
                 enabled=lambda: True, judge=None, llm=None):
        self.store, self.cfg, self.clock = store, cfg, clock
        self.notify, self.opener = notify, opener
        self.list_windows, self.lms, self.enabled = list_windows, lms, enabled
        self.holding = True  # 제안을 틈까지 모아 둔다. 데모는 끈다
        self.judge, self.llm = judge, llm
        self._lock = threading.Lock()  # 1분 확인과 이어하기가 겹치지 않게
        self._checked_at = None
        self._verified = {}  # 과목 id: 확인한 시각

    def tick(self):
        """1분에 한 번 판단한다."""
        with self._lock:
            now = self.clock.now()
            started = autos.unannounced(self.store)  # 1분 확인을 기다리지 않는다
            if started:
                self._say(now, started)
            stopped = study_off.unannounced(self.store)
            if stopped:
                self._say(now, stopped)
            self._deliver(now)
            if self._checked_at is not None and now - self._checked_at < CHECK_EVERY:
                return
            self._checked_at = now
            self._settle(now)
            if not control.is_paused(self.store):
                self._auto_open(now)
                self._plan(now)
                self._check(now)

    def _say(self, now, message):
        try:
            if self.enabled():
                self.notify(message)
        except Exception as e:
            self.store.add_event(now, "notify_error", type(e).__name__)

    def _plan(self, now):
        """이대로 하기로 한 오늘 계획: 시각마다 켜거나 알리고, 끝난 항목은 결과를 남긴다."""
        for item in plan.due_alerts(self.store, self.cfg, now, session.current(self.store)):
            if not self._start_planned(now, item):
                self._say(now, f"{item['title']} 할 시간이에요")
        plan.record_results(self.store, self.cfg, now)

    def _start_planned(self, now, item) -> bool:
        """하는 것이 없으면 묻지 않고 켠다. 켰으면 True."""
        key = item["key"]
        if (not session.acting(self.store) or session.current(self.store)
                or control.is_hand_study(self.store)
                or not any(t.key == key and not t.done and not t.submitted
                           for t in todos_for(self.store, self.cfg))):
            return False
        try:
            launcher.launch(self.store, self.cfg, key, now, self.list_windows(), self.opener,
                            source="plan")
        except Exception as e:  # 열지 못하면 알림으로
            self.store.add_event(now, "open_error", type(e).__name__)
            return False
        autos.post(self.store, now, item["title"], key, key=key,
                   since=self.store.get_state("session_since"))
        self.store.add_decision(now, json.dumps({"level": level(self.store)}), OPEN,
                                f"계획 시각이라 자동으로 켬: {key}", None)
        self._say(now, autos.message(item["title"]))
        return True

    def _auto_open(self, now):
        """"자동으로 켜기" 반복 일. 보통과 빡빡하게는 확인한 반복 일 모두. 해당 요일에 한 번만 판단하고 이유를 남긴다."""
        chosen, acting = self.store.routine_auto(), session.acting(self.store)
        for row in routines_for(self.store, self.cfg):
            number, today = row["id"], str(now.date())
            if (not (acting or number in chosen) or not decide.due_now(row, now)
                    or self.store.get_state(f"routine_auto_{number}") == today):
                continue
            self.store.set_state(f"routine_auto_{number}", today)
            target, why, asking = f"routine:{number}", None, False
            try:
                windows = self.list_windows()
                if decide.in_class(now, self.cfg):
                    why = "수업 시간"
                elif _running(self.store, self.cfg, row, windows):
                    why = "이미 켜져 있음"
                elif session.current(self.store) or control.is_hand_study(self.store):
                    asking = True  # 하던 것이 있으면 켜지 않고 묻는다
                else:
                    self._start_routine(now, row, target, windows)
            except Exception as e:  # 문구에는 경로나 제목이 섞일 수 있다
                self.store.add_event(now, "open_error", type(e).__name__)
                why = f"열기 실패: {type(e).__name__}"
            if why:
                action, reason = NONE, f"자동으로 켜지 않음: {why} ({target})"
            elif asking:
                action, reason = ASK, f"자동 켜기 대신 물음: 하는 일 있음 ({target})"
                self._launched = None
            else:
                action, reason = OPEN, f"자동으로 켜기: {target}"
            suggestion = None
            if why is None:
                name = routine.label(self.store, row["kind"], row["value"])
                if row["kind"] == "program":
                    name = name.removesuffix(".exe")
                if asking:
                    suggestion = self._announce(now, target, f"{name} 시간이에요. 켤까요?", action)
                elif not acting:
                    suggestion = self._announce(now, target, f"{name} 켰어요", action)
                else:
                    suggestion = self._announce(now, target, f"{name} 켰음", action,
                                                spoken=autos.message(name))
                    key = row["value"] if row["kind"] == "todo" else None
                    autos.post(self.store, now, name, target, key=key,
                               since=self.store.get_state("session_since") if key else None,
                               suggestion=suggestion)
            self.store.add_decision(now, json.dumps({"level": level(self.store)}), action,
                                    reason, suggestion)

    def _start_routine(self, now, row, target, windows):
        if row["kind"] == "todo":
            self._launched = launcher.launch(self.store, self.cfg, row["value"], now, windows,
                                             self.opener, source="routine")
        elif not launcher.open_one(self.store, self.cfg, row["kind"], row["value"], windows,
                                   self.opener):
            raise FileNotFoundError(target)
        else:
            self._launched = None

    def _announce(self, now, target, message, action, spoken=None) -> int:
        number = self.store.add_suggestion(
            ts=to_text(now), kind="routine", situation=target, target=target, action=action,
            level=level(self.store), message=message, delivery="sent")
        if self._launched:
            self.store.set_suggestion_launch(number, self._launched)
        try:
            if not self.enabled():
                self.store.set_delivery(number, "disabled")
            else:
                self.notify(spoken or message)
        except Exception as e:
            self.store.set_delivery(number, "failed")
            self.store.add_event(now, "notify_error", type(e).__name__)
        return number

    def offer_resume(self, key, break_start, now):
        """기록기가 쉬다 돌아온 순간을 찾았을 때."""
        with self._lock:
            if not control.is_paused(self.store):
                self._check(now, (key, break_start))

    def _context(self, now, returned):
        store, cfg = self.store, self.cfg
        recent = now - timedelta(seconds=3 * cfg.interval_sec)
        activities = store.activity_between(now - timedelta(hours=12), now)
        records = store.records_between(recent, now)
        record = records[-1] if records else None
        activity = activities[-1] if activities and activities[-1].ts >= recent else None

        # DeskMate 화면의 틱은 앞뒤가 휴식이면 휴식에 이어 센다.
        own = {r.ts for r in store.records_between(now - timedelta(hours=12), now)
               if r.reason == OWN}
        rest_sec, held, later = 0, 0, None
        for item in reversed(activities if activity else []):
            if later and (later - item.ts).total_seconds() > 3 * cfg.interval_sec:
                break
            if item.ts in own:
                held += cfg.interval_sec
            elif item.category == REST:
                rest_sec, held = rest_sec + held + cfg.interval_sec, 0
            else:
                break
            later = item.ts

        todos = todos_for(store, cfg)
        doing = set()
        if record and activity:
            doing.add(("program", record.app.lower()))
            doing.add(("file", activity.file))
            doing.add(("todo", activity.todo_key))
            doing.add(("site", routine.site_name(record.app, record.title)))
        started = store.get_state("session_since") if session.current(store) else ""
        past = tuple(decide.Past(
            from_text(r["ts"]), r["kind"], r["situation"], r["target"], r["action"],
            r["reaction"], from_text(r["reaction_ts"]) if r["reaction_ts"] else None,
            r["delivery"]) for r in store.suggestions())
        ask = None
        asked = self.judge.question(now) if self.judge and activity else None
        if asked and activity.category in (STUDY, REST):
            ask = (asked["app"], asked["title"], activity.category)

        held = frozenset(
            (r["kind"], r["target"]) for r in store.reviews()
            if r["llm_send"] == 0 and now - from_text(r["ts"]) < review.HOLD)

        return decide.Context(
            held=held, ask=ask, now=now, paused=control.is_paused(store), cfg=cfg, level=level(store), todos=tuple(todos),
            spent={t.key: len(store.task_ticks(t.key, now)) * cfg.interval_sec for t in todos},
            category=activity.category if activity else None,
            # 최근 기록이 없으면 앞에 있는지 알 수 없다.
            presence=record.presence if record else AWAY,
            hand_study=control.is_hand_study(store), rest_sec=rest_sec,
            started_at=from_text(started) if started else None,
            # DeskMate 화면을 보는 동안에도 제안을 보내지 않는다.
            excluded=bool(record) and (record.presence == EXCLUDED or record.reason == OWN),
            quiet_until=quiet_until(store), past=past,
            routines=tuple(routines_for(store, cfg)), doing=frozenset(doing),
            auto=frozenset(r["id"] for r in store.routines()) if session.acting(store)
            else frozenset(store.routine_auto()),
            resume=(returned[0], (now - returned[1]).total_seconds()) if returned else None)

    def _verify(self, key, now) -> str | None:
        """LMS 과제는 보내기 직전에 다시 읽는다. 확인하지 못하면 이유."""
        if not key or not key.startswith("lms:"):
            return None
        course = next((a["course_id"] for a in self.store.visible_assignments()
                       if f"lms:{a['id']}" == key), None)
        if course is None:
            return "과제를 찾을 수 없음"
        if course in self._verified and now - self._verified[course] < VERIFY_FOR:
            return None
        if self.lms is None:
            return "제출 확인 불가: LMS 설정 없음"
        try:
            lms_sync.refresh_course(self.lms, self.store, course)
        except Exception as e:  # 문구에는 과제 이름이 섞일 수 있다
            return f"제출 확인 실패: {type(e).__name__}"
        self._verified[course] = now
        return None

    def _choose(self, now, returned):
        """(상황, 판단). 제출 확인에 실패한 과제는 빼고 다시 판단한다."""
        verified, failed, problem = set(), set(), None
        while True:
            context = self._context(now, returned)
            context = replace(
                context,
                todos=tuple(t for t in context.todos if t.key not in failed),
                routines=tuple(r for r in context.routines if r["value"] not in failed))
            choice = decide.choose(context)
            if choice.action == NONE:
                return context, decide.Choice(NONE, reason=problem or choice.reason)
            key = todo_key_of(self.store, choice.kind, choice.target)
            if not key or not key.startswith("lms:") or key in verified:
                return context, choice
            reason = self._verify(key, now)
            if reason:
                problem = f"{reason} ({key})"
                failed.add(key)
            else:
                verified.add(key)  # 새로 읽은 내용으로 다시 판단한다

    def _check(self, now, returned=None):
        context, choice = self._choose(now, returned)
        number, action, reason = None, choice.action, choice.reason
        holds = choice.action != NONE and self._holds(context, choice)
        waiting = timing.load(self.store) if holds else {}
        # 시각이 중요한 반복 일 질문은 모아 둔 다른 제안을 밀어낸다.
        if waiting and not (choice.kind == "routine" != waiting["choice"]["kind"]):
            asked = decide._ask(context)  # 되묻기는 모아 둔 것에 밀리지 않는다
            if asked:
                choice, holds, action, reason = asked, False, asked.action, asked.reason
            else:  # 다시 검토하지 않는다
                action, reason = NONE, f"틈을 기다리는 중 ({choice.reason})"
                choice = decide.Choice(NONE)
        if choice.action != NONE:
            self._called_llm = False
            reviewed = self._review(context, choice)
            late = None
            if self._called_llm:  # 실패해도 제한 시간까지 기다렸을 수 있다.
                # 기다리는 동안 상황이 바뀌었을 수 있어 새로 읽는다.
                context = self._context(self.clock.now(), returned)
                now = context.now
                late = decide.blocked_now(context)
            if reviewed is not None and reviewed["send"] is False:
                self.store.add_review(now, choice.kind, choice.target, choice.action, False,
                                      reviewed["reason"], reviewed["message"])
                action, reason = NONE, f"LLM 검토: 보류 ({choice.reason})"
            elif late:
                action, reason = NONE, f"보내기 직전: {late} ({choice.reason})"
                if reviewed is not None:  # LLM 결정은 남긴다. 보낸 제안은 없다.
                    self.store.add_review(
                        now, choice.kind, choice.target, choice.action, reviewed["send"],
                        reviewed["reason"], reviewed["message"])
            elif holds:
                self._hold(context, choice, reviewed)
                action, reason = "wait", f"틈을 기다림: {choice.reason}"
            else:
                number = self._send(context, choice, returned, reviewed)
        self.store.add_decision(now, _seen(context), action, reason, number)

    def _holds(self, context, choice) -> bool:
        """틈을 기다릴 제안인가. 급한 것과 내가 미뤄 둔 것은 바로 보낸다."""
        return (self.holding and context.level != decide.STRICT
                and choice.kind in timing.HELD_KINDS
                and not choice.requested)

    def _sentence(self, context, choice, reviewed) -> str:
        message = self._message(context, choice)
        if reviewed:
            message = review.sentence(
                reviewed["message"], self._name(context, choice)) or message
        return message

    def _hold(self, context, choice, reviewed):
        timing.save(self.store, {
            "since": to_text(context.now), "choice": asdict(choice),
            "message": self._sentence(context, choice, reviewed), "reviewed": reviewed})

    def _deliver(self, now):
        """모아 둔 제안: 틈이 생겼거나 30분이 지났으면 보낸다."""
        held = timing.load(self.store)
        if not held:
            return
        since = from_text(held["since"])
        choice = decide.Choice(**held["choice"])
        paused = control.is_paused(self.store)
        found = timing.moment(self.store, self.cfg, since, now)
        if not found and not paused and now - since < timing.WAIT and since.date() == now.date():
            return
        context = self._context(now, None)
        why = self._drop(context, choice, since)
        if why is None and not found and context.presence == AWAY:
            return  # 돌아오면 보낸다
        timing.save(self.store, None)
        if why:
            self.store.add_decision(now, _seen(context), NONE,
                                    f"기다리다 보내지 않음: {why} ({choice.reason})", None)
            return
        number = self._send(context, choice, None, held["reviewed"], held["message"])
        how = f"기다렸다가 {found} 보냄" if found else "30분을 기다려 보냄"
        self.store.add_decision(now, _seen(context), choice.action, f"{how} ({choice.reason})",
                                number)

    def _drop(self, context, choice, since) -> str | None:
        now = context.now
        key = todo_key_of(self.store, choice.kind, choice.target)
        if context.paused:
            return "일시정지"
        if since.date() != now.date():
            return "날짜가 바뀜"
        # DeskMate 창을 연 것은 틈이다. 기록 제외 화면만 거른다.
        last = self.store.records_between(now - timedelta(seconds=3 * self.cfg.interval_sec), now)
        if last and last[-1].presence == EXCLUDED:
            return "기록 제외"
        if decide.in_class(now, self.cfg):
            return "수업 시간"
        if context.quiet_until and now < context.quiet_until:
            return "조용한 시간"
        if session.current(self.store):
            return "이미 하는 일 있음"
        if key and not any(t.key == key and not t.done and not t.submitted
                           for t in context.todos):
            return "끝난 할 일"
        if choice.kind == "rest" and context.category == TASK:
            return "이미 다시 하는 중"
        if decide.recent_count(context) >= getattr(self.cfg, f"alerts_per_hour_{context.level}"):
            return "한 시간 상한"
        return None

    def _name(self, context, choice) -> str | None:
        if choice.kind == "routine":
            row = _routine_of(self.store, choice.target)
            return routine.label(self.store, row["kind"], row["value"])
        return next((t.title for t in context.todos if t.key == choice.target), None)

    def _review(self, context, choice) -> dict | None:
        """{"send": True|False|None, "reason", "message"}. LLM 이 없으면 None.

        send 가 None 인 마감 위험은 문장만 받는다. 되묻기와 내가 요청한 재알림은 검토하지 않는다.
        """
        if self.llm is None or choice.kind == "classify":
            return None
        risk = choice.kind == "risk"
        if choice.requested and not risk:
            return None
        name = self._name(context, choice)
        self._called_llm = True
        answer = self.llm.ask(
            "message" if risk else "review",
            review.payload(self.cfg, context, choice, name),
            review.MESSAGE_SCHEMA if risk else review.REVIEW_SCHEMA)
        if answer is None:
            return None
        return {"send": None if risk else answer["send"], "reason": answer.get("reason"),
                "message": answer["message"]}

    def _message(self, context, choice) -> str:
        if choice.kind == "classify":
            return _QUESTIONS[context.ask[2]]
        if choice.kind == "routine":
            row = _routine_of(self.store, choice.target)
            return f"오늘도 {routine.label(self.store, row['kind'], row['value'])} 할까요?"
        title = next((t.title for t in context.todos if t.key == choice.target), None)
        if choice.kind == "next":
            return f"지금 {title} 할까요?"
        if choice.kind == "risk":
            return f"{title} 마감이 가까워요. 지금 시작할까요?"
        if choice.kind == "resume":
            return resume.message(title)
        return f"쉰 지 {int(context.rest_sec // 60)}분 됐어요. 다시 시작할까요?"

    def _send(self, context, choice, returned, reviewed=None, held=None) -> int:
        now = context.now
        message = held or self._sentence(context, choice, reviewed)
        target = choice.target
        if choice.kind == "classify":  # 답을 반영할 구간까지 남긴다
            since = self.judge.question(now)
            since = since["since"] if since else now
            target = json.dumps([*context.ask, to_text(since)], ensure_ascii=False)
        if returned:
            self.store.add_resume_offer(returned[1], choice.target, now)
        # 알림을 누르면 바로 보이도록 먼저 저장한다.
        number = self.store.add_suggestion(
            ts=to_text(now), kind=choice.kind, situation=choice.situation, target=target,
            action=choice.action, level=context.level, message=message, delivery="sent")
        if reviewed:
            self.store.add_review(now, choice.kind, choice.target, choice.action,
                                  reviewed["send"], reviewed["reason"], reviewed["message"],
                                  number)
        if choice.action == OPEN:
            try:
                launched = _open_target(self.store, self.cfg, choice.kind, choice.target, now,
                                        self.list_windows(), self.opener)
                if launched:
                    self.store.set_suggestion_launch(number, launched)
            except Exception as e:
                self.store.add_event(now, "open_error", type(e).__name__)
        try:
            if not self.enabled():
                self.store.set_delivery(number, "disabled")
            else:
                self.notify(message)
        except Exception as e:
            self.store.set_delivery(number, "failed")
            self.store.add_event(now, "notify_error", type(e).__name__)
        return number

    def _settle(self, now):
        """15분 안에 답이 없는 제안의 반응을 정한다. 전달 실패는 비워 둔다."""
        for row in self.store.suggestions(unanswered=True):
            sent = from_text(row["ts"])
            if row["delivery"] != "sent" or now - sent < ANSWER_WITHIN:
                continue
            used = row["action"] == OPEN and self._used(row, sent)
            self.store.react(row["id"], "accept" if used else "ignore", now, "auto")

    def _used(self, row, sent) -> bool:
        """연 항목을 합쳐 1분 이상 앞에 두었는지."""
        items = set()
        if row["launch_id"]:
            items = {(i["kind"], i["item"]) for i in self.store.launch_items(row["launch_id"])
                     if i["set"] in ("ours", "already_open")}
        elif row["kind"] == "routine":
            found = _routine_of(self.store, row["target"])
            items = {(found["kind"], found["value"])} if found else set()
        web = any(kind in ("url", "web") for kind, _ in items)
        ticks = 0
        for r in self.store.usage_between(sent, sent + ANSWER_WITHIN):
            if r["presence"] == AWAY:
                continue
            app = r["app"].lower()
            front = {("program", app), ("file", r["file"] or file_name(r["title"])),
                     ("site", routine.site_name(app, r["title"]))}
            ticks += bool(front & items) or (web and app in WEB_BROWSERS)
        return ticks * self.cfg.interval_sec >= USED_SEC
