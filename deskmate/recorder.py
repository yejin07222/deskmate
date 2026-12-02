"""5초마다 한 번 기록하는 기록기."""
import threading
import time
from datetime import datetime, timedelta

from . import control, idle_review, session
from .models import ACTIVE, AWAY, EXCLUDED, KST, READING, AudioSource, Record
from .presence import decide_presence
from .privacy import has_excluded_word, redact_title

CRASH_EXIT_CODE = 1


class SystemClock:
    def now(self):
        return datetime.now(KST)


class Recorder:
    def __init__(self, cfg, store, probe, clock, ask=None):
        self.cfg = cfg
        self.store = store
        self.probe = probe
        self.clock = clock
        self.ask = ask
        self._last_ts = None  # 이번 실행에서 마지막으로 기록한 시각
        self._asking = set()

    def tick(self) -> Record | None:
        if control.is_paused(self.store):
            self._last_ts = None
            return None

        sample = self.probe.sample()
        hand_study = control.is_hand_study(self.store)
        filled = self._fill_gap(sample.ts, hand_study)

        if self._is_excluded(sample):
            # 시각만 남긴다. 앱, 제목, 소리, 걸린 단어는 저장하지 않는다.
            record = Record(sample.ts, "", None, EXCLUDED, EXCLUDED)
            self.store.insert_records([record])
            self._last_ts = sample.ts
            session.process(self.store, self.cfg, filled + [record])
            return record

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
        session.process(self.store, self.cfg, filled + [record])

        if self.ask is not None and presence == ACTIVE:
            self._review_idle(sample.ts)
        return record

    def _is_excluded(self, sample):
        texts = [sample.app, sample.title]
        for a in sample.audio:
            texts += (a.app, a.title)
        return any(has_excluded_word(t, self.cfg.exclude_words) for t in texts)

    def _fill_gap(self, now, hand_study):
        """실행 중에 틱이 크게 벌어졌으면 절전으로 보고 빈칸을 채운다."""
        last = self._last_ts
        interval = self.cfg.interval_sec
        if last is None or (now - last).total_seconds() <= 3 * interval:
            return []
        # 틱 사이에 일시정지·재개가 있었으면 채우지 않는다.
        if any(e.kind in ("pause", "resume") and e.ts > last
               for e in self.store.events_between(last, now)):
            return []
        presence, reason = (READING, "hand_study") if hand_study else (AWAY, "sleep")
        limit = now - timedelta(seconds=interval / 2)
        rows = []
        ts = last + timedelta(seconds=interval)
        while ts < limit:
            rows.append(Record(ts, "", None, presence, reason))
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
            self.store.add_event(self.clock.now(), kind, f"{type(error).__name__}: {error}")
        except Exception:
            pass  # DB 자체가 고장이면 남길 곳이 없다

    def run(self, stop: threading.Event) -> int:
        """stop 이 켜지거나 중지 요청이 오면 0, 오류면 0이 아닌 코드."""
        interval = self.cfg.interval_sec
        last_warning = None
        try:
            control.clear_stop_request(self.store)
            self.store.add_event(self.clock.now(), "start")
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
