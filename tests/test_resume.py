"""요구사항 51 — 이어하기. 알림은 notify(todo_key, 문구) 콜백.

resume.accept(store, cfg, key, now, open_windows, opener)
"""
import pytest

from conftest import run_ticks
from stage3 import Desk, Opener, add_todo, audio, show, start, win

MINUTE = 12  # 틱 수


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path / "desk")


class Case:
    def __init__(self, desk, cfg, store, probe, clock):
        self.desk, self.cfg, self.store = desk, cfg, store
        self.probe, self.clock = probe, clock
        self.offers = []
        self.recorder = desk.recorder(cfg, store, probe, clock,
                                      notify=lambda *args: self.offers.append(args))
        self.key = add_todo(store)

    def run(self, minutes):
        run_ticks(self.recorder, self.clock, int(minutes * MINUTE))

    def work(self, minutes=6):
        start(self.store, self.key, self.clock)
        self.probe.audio = audio("spotify.exe")
        show(self.probe, self.desk.report, self.desk.music)
        self.run(minutes)
        self.probe.audio = ()

    def away(self, minutes=6, *left_open):
        show(self.probe, self.desk.blank, *left_open)
        self.probe.idle = 600.0
        self.run(minutes)
        self.probe.idle = 0.0


@pytest.fixture
def case(desk, cfg, store, probe, clock):
    return Case(desk, cfg, store, probe, clock)


def test_offers_once_after_away(case):
    """51-A"""
    case.work()
    case.away()
    assert case.offers == []  # 돌아오기 전에는 묻지 않는다
    case.run(3)

    ((key, message),) = case.offers
    assert key == case.key
    assert message == "아까 하던 가짜 보고서 작성 이어서 할까요?"


def test_after_rest_waits_for_same_task(case):
    """51-A: 휴식 뒤에는 같은 할 일이 앞에 와야 "돌아옴"."""
    case.work()
    show(case.probe, win("chrome.exe", "Netflix - Chrome"))
    case.run(6)
    assert case.offers == []
    show(case.probe, win("winword.exe", "가짜 보고서 작성 - Word"))
    case.run(1)
    assert len(case.offers) == 1


@pytest.mark.parametrize("work, away", [(6, 4), (4, 6)])
def test_too_short(case, work, away):
    """51-A"""
    case.work(work)
    case.away(away)
    case.run(1)
    assert case.offers == []


def test_nothing_closed(case):
    """51-A"""
    case.work()
    case.away(6, case.desk.report, case.desk.music)
    case.run(1)
    assert case.offers == []


def test_done_todo(case):
    """51-A"""
    from deskmate import todos

    case.work()
    case.away(3)
    todos.set_done(case.store, case.key, True, case.clock.now())
    case.away(3)
    case.run(1)
    assert case.offers == []


def test_paused(case):
    """51-A"""
    from deskmate import control

    case.work()
    control.set_paused(case.store, True, case.clock.now())
    case.away()
    case.run(1)
    assert case.offers == []


def test_accept_opens_only_closed(case):
    """51-B"""
    from deskmate import resume

    case.work()
    case.away(6, case.desk.music)
    case.run(1)
    opener = Opener()
    assert len(case.offers) == 1 and opener.opened == []

    resume.accept(case.store, case.cfg, case.key, case.clock.now(), (case.desk.music,), opener)

    assert opener.opened == [case.desk.paths["report.docx"]]
    assert case.store.launches()[-1]["source"] == "resume"


def test_accept_starts_the_task(case):
    """51-D: 수락은 "시작"과 같다. 수락 전에는 시작한 일이 아니다."""
    from deskmate import resume
    from stage3 import started

    case.work()
    case.away(11)  # 10분 넘게 비워 시작한 일이 끝난다
    case.run(1)
    assert len(case.offers) == 1 and started(case.store) is None

    resume.accept(case.store, case.cfg, case.key, case.clock.now(), (), Opener())
    assert started(case.store) == case.key

    show(case.probe, win("chrome.exe", "검색 결과 - Chrome"))
    case.run(1)
    last = case.store.activity_between(case.clock.now().replace(hour=0), case.clock.now())[-1]
    assert (last.category, last.todo_key) == ("task", case.key)


# 4단계 — 22-H, 22-J
@pytest.mark.parametrize("browser_open", [False, True])
def test_web_only_when_browser_closed(tmp_path, cfg, store, probe, clock, browser_open):
    from deskmate import resume
    from stage4 import Web, web_opened

    offers = []
    web = Web(tmp_path / "web", cfg, store, probe, clock,
              notify=lambda *args: offers.append(args))
    web.start()
    web.see("page", 6, address="https://site.example.com/p?token=SECRET&page=2")
    web.resolve()
    left = (web.window("전혀 다른 탭"),) if browser_open else ()
    show(probe, web.blank, *left)
    probe.idle = 600.0
    web.run(6)
    probe.idle = 0.0
    web.run(1)

    assert len(offers) == (0 if browser_open else 1)
    opener = Opener()
    resume.accept(store, cfg, web.key, clock.now(), left, opener)
    expected = [] if browser_open else ["https://site.example.com/p?page=2"]
    assert web_opened(opener) == expected


def test_web_resume_does_not_start_browser_separately(tmp_path, cfg, store, probe, clock):
    from deskmate import resume
    from deskmate.models import AudioSource
    from stage4 import Web, url

    web = Web(tmp_path / "web", cfg, store, probe, clock)
    web.start()
    probe.audio = (AudioSource("whale.exe", "page - Whale"),)
    web.see("page", 6)
    probe.audio = ()
    web.resolve()
    show(probe, web.blank)
    probe.idle = 600.0
    web.run(6)
    probe.idle = 0.0
    web.run(1)

    opener = Opener()
    resume.accept(store, cfg, web.key, clock.now(), (), opener)
    assert opener.opened == [url("page")]


# 5단계 — 51: 이어하기는 coach 를 거친다
def _coached(case, level, **settings):
    from deskmate import coach
    from stage5 import Alerts, config

    cfg = config(case.cfg.data_dir, **{"work_hours": (), **settings})
    alerts, opener = Alerts(), Opener()
    coach.set_level(case.store, level)
    helper = coach.Coach(case.store, cfg, case.clock, notify=alerts, opener=opener,
                         list_windows=lambda: case.probe.windows, lms=None,
                         enabled=lambda: True)
    case.recorder = case.desk.recorder(cfg, case.store, case.probe, case.clock, coach=helper)
    return alerts, opener


def _resumes(case):
    from stage5 import rows

    return [r for r in rows(case.cfg.data_dir, "suggestions", "kind, action")
            if r[0] == "resume"]


@pytest.mark.parametrize("level, action", [
    ("quiet", "ask"), ("normal", "ask"), ("strict", "open")])
def test_resume_by_level(case, level, action):
    from conftest import wait_until

    alerts, opener = _coached(case, level)
    case.work()
    case.away()
    case.run(1)
    assert wait_until(lambda: _resumes(case) == [("resume", action)])
    if action == "open":
        assert wait_until(lambda: case.desk.paths["report.docx"] in opener.opened)
    else:
        assert wait_until(lambda: "아까 하던 가짜 보고서 작성 이어서 할까요?" in alerts.sent)
        assert opener.opened == []


def test_resume_not_in_class(case):
    alerts, opener = _coached(case, "strict", class_times=("수 09:00-12:00",))
    case.work()
    case.away()
    case.run(1)
    assert _resumes(case) == [] and alerts.sent == [] and opener.opened == []
