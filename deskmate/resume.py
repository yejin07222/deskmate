"""이어하기 (요구사항 51): 물을 때를 판단하고, 수락하면 닫힌 것만 연다."""
from . import env_remove, environment, launcher
from .classify import REST, STUDY, TASK, normalize
from .models import ACTIVE, AWAY, OWN

MIN_WORK_SEC = 300
MIN_BREAK_SEC = 300
RESET_GAP_SEC = 600  # 일시정지와 꺼짐이 이보다 길면 처음부터 센다


class Tracker:
    """틱을 차례로 받아, 한 할 일을 하다 쉬고 돌아온 순간을 찾는다."""

    def __init__(self, interval_sec):
        self.interval = interval_sec
        self.last_ts = None
        self._reset(None)

    def _reset(self, key):
        self.key = key
        self.work = 0
        self._end_break()

    def _end_break(self):
        self.rest = 0
        self.break_start = None
        self.after_away = False

    def observe(self, record, activity, todos):
        """돌아온 틱이면 (할 일 key, 휴식 시작 시각), 아니면 None."""
        if (self.last_ts is not None
                and (record.ts - self.last_ts).total_seconds() > RESET_GAP_SEC + self.interval):
            self._reset(None)
        self.last_ts = record.ts
        if record.reason == OWN:
            return self._observe_own(record)
        category = activity.category
        if category is None:
            return None

        long_break = self.rest >= MIN_BREAK_SEC
        returned = False
        if long_break and category != AWAY:
            if self.after_away:  # 자리 비움 뒤에는 첫 입력
                returned = record.presence == ACTIVE
            else:  # 휴식 뒤에는 같은 할 일이나 같은 과목 공부
                returned = activity.todo_key == self.key or (
                    category == STUDY and self._same_course(record.title, todos))

        found = None
        if returned:
            if self.work >= MIN_WORK_SEC:
                found = (self.key, self.break_start)
            self._reset(self.key)  # 한 번의 휴식에 한 번만

        if category in (AWAY, REST):
            if self.key:
                self.break_start = self.break_start or record.ts
                self.rest += self.interval
                self.after_away = category == AWAY
        elif category == TASK:
            if activity.todo_key != self.key:
                self._reset(activity.todo_key)
            elif self.rest < MIN_BREAK_SEC:
                self._end_break()
            self.work += self.interval
        elif self.rest < MIN_BREAK_SEC:
            self._end_break()
        return found

    def _observe_own(self, record):
        """DeskMate 화면에 입력한 틱. 휴식은 이어 세고, 자리 비움 뒤의 첫 입력이면 돌아온 것."""
        if not self.rest:
            return None
        if not self.after_away:
            self.rest += self.interval
            return None
        if (record.presence != ACTIVE or self.rest < MIN_BREAK_SEC
                or self.work < MIN_WORK_SEC):
            return None
        found = (self.key, self.break_start)
        self._reset(self.key)
        return found

    def _same_course(self, title, todos):
        course = next((normalize(t.course) for t in todos if t.key == self.key), "")
        return bool(course) and course in normalize(title)


def targets(store, cfg, key, until, open_windows) -> set:
    """until 이전 마지막 작업 때 열려 있었고 지금 닫힌 파일과 작업 동반 프로그램 중 열 수 있는 것."""
    previous = set(environment.last_session(store, key, until))
    opened = launcher.open_items(cfg, open_windows)
    env = environment.build(store, key, until, cfg.interval_sec)
    # 뒤 탭은 볼 수 없으므로, 주소는 그 브라우저의 창이 하나도 없을 때만 닫힘으로 본다.
    running = {w.app.lower() for w in open_windows}
    browser_open = {("web", url) for url, app in env.web if app in running}
    return {item for item, _ in launcher.targets(store, cfg, env, key)
            if item[0] != "url" and item in previous and item not in browser_open
            and not launcher.is_open(item, opened)}


def message(title: str) -> str:
    return f"아까 하던 {title} 이어서 할까요?"


def accept(store, cfg, key, now, open_windows, opener) -> int:
    """닫힌 것만 연다. 열기 기록 번호를 돌려준다."""
    # 돌아온 뒤에 다시 일했어도 "아까"는 휴식 전의 작업이다.
    until = store.pending_resume(key) or now
    env_remove.update(store, key, now)
    only = targets(store, cfg, key, until, open_windows)
    number = launcher.launch(store, cfg, key, now, open_windows, opener,
                             source="resume", only=only, until=until)
    store.accept_resume(key, now)
    return number
