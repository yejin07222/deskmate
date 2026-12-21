"""5초마다 한 번 기록하는 기록기."""
import threading
import time
from datetime import datetime, timedelta

from . import companion, control, history, idle_review, resume, routine, session
from . import study_off
from .heartbeat import SLEEP_SILENCE_SEC, Heartbeat
from .models import ACTIVE, AWAY, EXCLUDED, KST, OWN, READING, AudioSource, Record
from .presence import decide_presence
from .store import from_text
from .privacy import WEB_BROWSERS, has_excluded_word, redact_title
from .recent_files import Resolver
from .todos import list_todos
from .windows import is_own_window, visible_windows, window_file

CRASH_EXIT_CODE = 1


def _own(record) -> bool:
    """DeskMate 화면이 맨 앞이던 틱. 입력이 없던 것은 앱이 빈 "자리 비움"이다."""
    return record.reason == OWN or (not record.app and record.reason == "idle_away")


class SystemClock:
    def now(self):
        return datetime.now(KST)


class Recorder:
    def __init__(self, cfg, store, probe, clock, ask=None, recent=None, notify=None,
                 coach=None, judge=None):
        self.cfg = cfg
        self.store = store
        self.probe = probe
        self.clock = clock
        self.ask = ask
        self._last_ts = None  # 이번 실행에서 마지막으로 기록한 시각
        self.heartbeat = None  # 실행 중에만 있다. 없으면 빈틈을 절전으로 본다
        self._asking = set()
        self._files = Resolver(cfg.search_folders, recent)
        self._logged = set()
        self.notify = notify
        self._resume = resume.Tracker(cfg.interval_sec)
        self._resolved_at = None
        self._resolver = None
        self._silent = {}  # 미디어 세션 없이 소리 낸 브라우저의 연속 틱 수
        self._media_missing = set()
        self._routine_date = None
        self.coach = coach
        self.judge = judge
        self._coaching = None
        self._study = study_off.Watch(store, cfg)

    def tick(self) -> Record | None:
        if control.is_paused(self.store):
            self._last_ts = None
            return None

        sample = self.probe.sample()
        self._find_routines(sample.ts)
        hand_study = self._check_study(sample)
        filled = self._fill_gap(sample, hand_study)

        if self._is_excluded(sample):
            # 시각만 남긴다. 앱, 제목, 소리, 걸린 단어는 저장하지 않는다.
            record = Record(sample.ts, "", None, EXCLUDED, EXCLUDED)
            self.store.insert_records([record])
            self._last_ts = sample.ts
            # 제외 틱에는 열린 창을 알 수 없으므로 묻지 않는다.
            self._observe(filled + [record], self._interpret(filled + [record]))
            self._run_coach()
            return record

        if is_own_window(sample.app, sample.title or ""):
            return self._tick_own(sample, hand_study, filled)

        exclude = self.cfg.exclude_apps
        # 공부 자료 판단은 제외 앱의 제목을 지우기 전에 한다. 제목은 저장되지 않는다.
        presence, reason = decide_presence(sample, self.cfg, hand_study)
        record = Record(
            ts=sample.ts,
            app=sample.app,
            title=redact_title(sample.app, sample.title, exclude),
            presence=presence,
            reason=reason,
            audio=tuple(AudioSource(a.app, redact_title(a.app, a.title, exclude))
                        for a in sample.audio))
        self.store.insert_records([record])
        self._last_ts = sample.ts
        self._refresh_recent()
        activities = self._interpret(filled + [record])
        self._track(sample)
        self._watch_tabs(record, activities[-1], sample)
        self._media_status(sample)
        for found in self._observe(filled + [record], activities):
            self._offer_resume(*found, sample)

        self._resolve_urls(sample.ts)

        if self.ask is not None and presence == ACTIVE:
            self._review_idle(sample.ts)
        self._run_coach()
        return record

    def _tick_own(self, sample, hand_study, filled) -> Record:
        """DeskMate 화면이 맨 앞: 프로그램, 제목, 소리는 남기지 않고 흐름은 잇는다.

        입력이 없으면 보통의 자리 비움이다. 열린 창 추적은 계속한다 ("시작"은 늘 여기서 누른다).
        """
        presence, reason = decide_presence(sample, self.cfg, hand_study)
        record = Record(sample.ts, "", None, presence, reason if presence == AWAY else OWN)
        self.store.insert_records([record])
        self._last_ts = sample.ts
        self._refresh_recent()
        activities = self._interpret(filled + [record])
        self._track(sample)
        for found in self._observe(filled + [record], activities):
            self._offer_resume(*found, sample, in_window=record.reason == OWN)
        self._resolve_urls(sample.ts)
        if self.ask is not None and presence == ACTIVE:
            self._review_idle(sample.ts)
        self._run_coach()
        return record

    def _check_study(self, sample) -> bool:
        """공부 모드인지. 끌 때가 됐으면 빈칸을 채우기 전에 끈다."""
        if not control.is_hand_study(self.store):
            self._study.reset()
            if sample.idle_seconds < 60:
                study_off.seen(self.store, sample.ts)
            return False
        last = self._last_ts or next(self.store.latest_presence(), (None,))[0]
        why = self._study.check(sample, last)
        if why is None:
            return True
        self._study.reset()
        study_off.off(self.store, sample.ts, why)
        return False

    def _run_coach(self):
        """1분 확인. LMS 조회와 알림이 틱을 막지 않게 따로 돈다."""
        if self.coach is not None and (self._coaching is None or not self._coaching.is_alive()):
            self._coaching = self._background("coach_error", self.coach.tick)

    def _find_routines(self, now):
        """기록기 시작 때와 날짜가 바뀔 때 반복 일을 다시 계산한다."""
        if self._routine_date != now.date():
            self._routine_date = now.date()
            self._background("routine_error", routine.update, self.store, self.cfg, now)

    def _background(self, error_kind, work, *args) -> threading.Thread:
        """틱을 막지 않게 워커 스레드에서. 오류 문구에는 제목이 섞일 수 있어 종류만 남긴다."""
        def run():
            try:
                work(*args)
            except Exception as e:
                self._log(error_kind, type(e).__name__)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        return thread

    def _refresh_recent(self):
        try:
            self._files.refresh()
        except Exception as e:  # 최근 파일을 못 읽어도 기록은 계속한다
            self._files.entries = []
            self._log_once("recent_error", e)

    def _log_once(self, kind, error):
        if kind not in self._logged:
            self._logged.add(kind)
            self._log(kind, error if isinstance(error, str) else type(error).__name__)

    def _interpret(self, records):
        def name_of(app, title):
            name = window_file(app, title, self._files.entries)
            return None if has_excluded_word(name, self.cfg.exclude_words) else name

        activities = session.process(self.store, self.cfg, records, name_of)
        if self.judge is not None:
            try:
                # DeskMate 화면의 틱은 판단, 정답 표본, 작업 동반에 넣지 않는다.
                seen = [i for i, r in enumerate(records) if not _own(r)]
                if seen:
                    judged = self.judge.apply([records[i] for i in seen],
                                              [activities[i] for i in seen])
                    for i, activity in zip(seen, judged):
                        activities[i] = activity
                if not _own(records[-1]):
                    companion.observe(self.store, self.cfg, records[-1])
            except Exception as e:  # 판단이 실패해도 규칙 결과로 기록은 계속한다
                self._log_once("judge_error", e)
        return activities

    def _track(self, sample):
        """열린 창과 파일 경로를 남긴다. 일시정지와 제외 틱에는 부르지 않는다."""
        windows = visible_windows(sample.windows, self.cfg, self._files.entries)
        self.store.track_windows(windows, sample.ts, 3 * self.cfg.interval_sec)
        for _, name in windows:
            if name:
                path = self._files.path_of(name)
                if path and not has_excluded_word(path, self.cfg.exclude_words):
                    self.store.save_file(name, path, sample.ts)
        return windows

    def _watch_tabs(self, record, activity, sample):
        """"시작"한 일로 분류된 틱의 앞 탭과 소리 내는 탭을 남긴다. 본 시각 기준."""
        key = session.current(self.store)
        if key is None or activity.todo_key != key:
            return
        tabs = []
        if record.app.lower() in WEB_BROWSERS and record.title:
            tabs.append((record.app.lower(), record.title, "front"))
        for source in record.audio:
            app = source.app.lower()
            if app not in WEB_BROWSERS:
                continue
            playing = [m.title for m in sample.media if m.app == app] or [source.title]
            tabs += [(app, redact_title(app, title, self.cfg.exclude_apps), "sound")
                     for title in playing]
        for app, title, kind in tabs:
            if title:
                self.store.see_web_tab(key, app, title, kind, record.ts,
                                       2 * self.cfg.interval_sec)

    def _media_status(self, sample):
        """status 에 보일 미디어 정보 상태. 브라우저 이름과 예외 종류만 남긴다."""
        if sample.media_error:
            self._log_once("media_error", sample.media_error)
        self._set_state("media_error", sample.media_error)

        playing = {m.app for m in sample.media}
        sounding = {a.app.lower() for a in sample.audio} & set(WEB_BROWSERS)
        self._silent = {app: self._silent.get(app, 0) + 1 for app in sounding - playing}
        self._media_missing -= playing
        self._media_missing |= {app for app, ticks in self._silent.items()
                                if ticks * self.cfg.interval_sec >= 60}
        self._set_state("media_missing", ", ".join(sorted(self._media_missing)))

    def _set_state(self, key, value):
        if self.store.get_state(key) != value:
            self.store.set_state(key, value)

    def _observe(self, records, activities):
        todos = list_todos(self.store, include_done=True)
        found = [self._resume.observe(r, a, todos) for r, a in zip(records, activities)]
        return [f for f in found if f]

    def _offer_resume(self, key, break_start, sample, in_window=False):
        """in_window: DeskMate 를 보며 돌아옴. 알리지 않고 창에만 띄운다."""
        todo = next((t for t in list_todos(self.store, include_done=True) if t.key == key), None)
        if todo is None or todo.done or todo.submitted:
            return
        if any(r["todo_key"] == key and from_text(r["ts"]) >= break_start
               for r in self.store.launches()):
            return  # 쉬기 시작한 뒤 이미 "시작", "이어하기"를 눌렀다
        if not resume.targets(self.store, self.cfg, key, break_start, sample.windows):
            return
        if in_window:
            self.store.add_resume_offer(break_start, key, sample.ts)
            return
        if self.coach is not None:  # 보낼지는 coach 가 정한다
            self._background("coach_error", self.coach.offer_resume, key, break_start, sample.ts)
            return
        self.store.add_resume_offer(break_start, key, sample.ts)
        if self.notify is not None:
            try:
                self.notify(key, resume.message(todo.title))
            except Exception as e:
                self._log_once("notify_error", e)

    def _resolve_urls(self, now):
        """주소 찾기는 60초에 한 번, 틱을 막지 않게 워커 스레드에서."""
        if not self.cfg.browser_history_dirs:
            return
        if self._resolved_at is not None and time.monotonic() - self._resolved_at < 60:
            return
        if self._resolver is not None and self._resolver.is_alive():
            return
        self._resolved_at = time.monotonic()

        def work():
            try:
                history.resolve(self.store, self.cfg, now)
            except Exception as e:  # 오류 문구에는 경로가 섞일 수 있다
                self._log("history_error", type(e).__name__)

        self._resolver = threading.Thread(target=work, daemon=True)
        self._resolver.start()

    def _is_excluded(self, sample):
        texts = [sample.app, sample.title]
        for a in sample.audio:
            texts += (a.app, a.title)
        texts += [m.title for m in sample.media]
        return any(has_excluded_word(t, self.cfg.exclude_words) for t in texts)

    def _fill_gap(self, sample, hand_study):
        """실행 중에 틱이 크게 벌어졌으면 빈칸을 채운다. 절전이면 자리 비움으로,
        기록기가 느려서 늦은 것이면 앞 상태를 잇거나 비워 둔다 (박동으로 구분)."""
        now = sample.ts
        last = self._last_ts
        interval = self.cfg.interval_sec
        if last is None or (now - last).total_seconds() <= 3 * interval:
            return []
        # 틱 사이에 일시정지와 재개가 있었으면 채우지 않는다.
        if any(e.kind in ("pause", "resume") and e.ts > last
               for e in self.store.events_between(last, now)):
            return []
        lagged = (self.heartbeat is not None
                  and self.heartbeat.longest_silence(last, now) < SLEEP_SILENCE_SEC)
        before = None
        if lagged:
            found = self.store.records_between(last, last)
            before = found[-1] if found else None
            same = (before is not None and before.presence != EXCLUDED
                    and before.app == sample.app
                    and (before.title is None or before.title == sample.title)
                    and before.presence == decide_presence(sample, self.cfg, hand_study)[0])
            self._log("lag_gap", f"{(now - last).total_seconds():.0f}s "
                                 f"{'이어서 채움' if same else '비워 둠'}")
            if not same:
                return []
        presence, reason = (READING, "hand_study") if hand_study else (AWAY, "sleep")
        limit = now - timedelta(seconds=interval / 2)
        rows = []
        ts = last + timedelta(seconds=interval)
        while ts < limit:
            rows.append(Record(ts, before.app, before.title, before.presence, before.reason)
                        if before else Record(ts, "", None, presence, reason))
            ts += timedelta(seconds=interval)
        self.store.insert_records(rows)
        return rows

    def _review_idle(self, now):
        span = idle_review.find_idle_span(self.store, now, self.cfg)
        if span is None or span.start in self._asking:
            return
        self._asking.add(span.start)
        # 답을 기다리는 동안에도 기록은 계속한다.
        threading.Thread(target=self._ask_and_apply, args=(span,), daemon=True).start()

    def _ask_and_apply(self, span):
        try:
            idle_review.review_return(self.store, span, self.ask(span))
        except Exception as e:
            self._log("ask_error", e)
        finally:
            self._asking.discard(span.start)

    def _log(self, kind, error):
        try:
            # 문자열이면 그대로 남긴다 (경로나 제목이 섞일 수 있는 오류는 종류만).
            detail = error if isinstance(error, str) else f"{type(error).__name__}: {error}"
            self.store.add_event(self.clock.now(), kind, detail)
        except Exception:
            pass  # DB 자체가 고장이면 남길 곳이 없다

    def run(self, stop: threading.Event) -> int:
        """stop 이 켜지거나 중지 요청이 오면 0, 오류면 0이 아닌 코드."""
        interval = self.cfg.interval_sec
        last_warning = None
        beat_stop = None
        try:
            control.clear_stop_request(self.store)
            self.store.add_event(self.clock.now(), "start")
            history.remove_leftovers()
            self.heartbeat = Heartbeat(self.clock)
            beat_stop = threading.Event()
            threading.Thread(target=self.heartbeat.run, args=(beat_stop,), daemon=True).start()
            deadline = time.monotonic()
            while not stop.is_set() and not control.stop_requested(self.store):
                began = time.monotonic()
                self.tick()
                ended = time.monotonic()
                if ended - began > interval and (last_warning is None or ended - last_warning >= 60):
                    last_warning = ended
                    self.store.add_event(self.clock.now(), "slow_tick", f"{ended - began:.1f}s")
                deadline += interval
                if ended - deadline > interval:  # 절전에서 깨어남: 밀린 틱을 몰아 돌지 않는다
                    deadline = ended
                stop.wait(max(0.0, deadline - ended))
            control.clear_stop_request(self.store)
            self.store.add_event(self.clock.now(), "stop")
            return 0
        except Exception as e:
            self._log("crash", e)
            return CRASH_EXIT_CODE
        finally:
            if beat_stop is not None:
                beat_stop.set()
