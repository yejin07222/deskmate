"""DeskMate 창이 맨 앞인 시간은 "투명" (PLAN.md). 가짜 데이터만."""
from datetime import timedelta
from urllib.parse import urlencode

import pytest

from conftest import T0, db_bytes, run_ticks
from stage3 import Opener, activity, add_todo, audio, front, start, started
from stage5 import config

OWN = ("msedge.exe", "DeskMate")


def records(store):
    return store.records_between(T0 - timedelta(hours=1), T0 + timedelta(hours=1))


def status(cfg, store, clock):
    from deskmate import web

    app = web.App(store, cfg, clock, Opener(), lambda: ())
    return app._status_text()


@pytest.mark.parametrize("app, title", [OWN, ("whale.exe", "DeskMate - Whale")])
def test_nothing_stored(recorder, probe, clock, store, data_dir, app, title):
    """O-1"""
    probe.audio = audio("가짜플레이어.exe")
    front(probe, app, title)
    run_ticks(recorder, clock, 3)
    assert [(r.app, r.title, r.presence, r.audio) for r in records(store)] == [
        ("", None, "active", ())] * 3
    assert [a.category for a in activity(store)] == [None] * 3
    assert "가짜플레이어".encode() not in db_bytes(data_dir)


def test_same_name_elsewhere_is_recorded(recorder, probe, clock, store):
    """O-1"""
    front(probe, "code.exe", "DeskMate - Visual Studio Code")
    run_ticks(recorder, clock, 1)
    assert records(store)[0].title == "DeskMate - Visual Studio Code"


def test_started_task_kept_and_not_counted(recorder, probe, clock, store):
    """O-2"""
    key = add_todo(store)
    start(store, key, clock)
    front(probe, *OWN)
    run_ticks(recorder, clock, 240)  # 20분
    assert started(store) == key and store.task_ticks(key, clock.now()) == []


def test_no_rest_or_suggestion(data_dir, store, probe, clock):
    """O-2"""
    from deskmate import coach
    from deskmate.recorder import Recorder
    from stage5 import Alerts

    cfg = config(data_dir)
    add_todo(store)
    coach.set_level(store, "strict")
    alerts = Alerts()
    teller = coach.Coach(store, cfg, clock, notify=alerts, opener=Opener())
    recorder = Recorder(cfg, store, probe, clock)
    front(probe, *OWN)
    for _ in range(240):
        recorder.tick()
        teller.tick()
        clock.advance(5)
    assert alerts.sent == []
    assert teller._context(clock.now(), None).rest_sec == 0


@pytest.mark.parametrize("title, words", [("Netflix", "쉬는 중"), ("가짜 강의 자료", "공부 중")])
def test_status_keeps_previous(cfg, recorder, probe, clock, store, title, words):
    """O-3"""
    front(probe, "whale.exe", title)
    run_ticks(recorder, clock, 3)
    assert status(cfg, store, clock) == words
    front(probe, *OWN)
    run_ticks(recorder, clock, 60)  # 5분
    assert status(cfg, store, clock) == words


def test_excluded_word_still_says_excluded(data_dir, store, probe, clock):
    """O-3"""
    from deskmate.recorder import Recorder

    cfg = config(data_dir, exclude_words=("SecretApp",))
    recorder = Recorder(cfg, store, probe, clock)
    front(probe, "whale.exe", "Netflix")
    run_ticks(recorder, clock, 2)
    front(probe, "SecretApp.exe", "x")
    run_ticks(recorder, clock, 2)
    assert status(cfg, store, clock) == "기록 제외"


def test_status_without_earlier_record(cfg, recorder, probe, clock, store):
    """O-3"""
    front(probe, *OWN)
    run_ticks(recorder, clock, 3)
    assert status(cfg, store, clock) == "기록 없음"


# ---- 흐름을 끊지 않는다 ----

class Flow:
    """가짜 책상에서 기록기를 돌린다. 5초 틱, 분 단위."""

    def __init__(self, tmp_path, data_dir, store, probe, clock):
        from stage3 import Desk

        self.cfg = config(data_dir)
        self.desk = Desk(tmp_path / "desk")
        self.store, self.probe, self.clock = store, probe, clock
        self.notified, self.opener = [], Opener()
        self.recorder = self.desk.recorder(self.cfg, store, probe, clock,
                                           notify=lambda *a: self.notified.append(a))

    def run(self, minutes):
        run_ticks(self.recorder, self.clock, int(minutes * 12))

    def see(self, front_window, minutes, *back):
        from stage3 import show

        self.probe.idle = 0.0
        show(self.probe, front_window, *back)
        self.run(minutes)

    def own(self, minutes, *back):
        from stage3 import win

        self.see(win("msedge.exe", "DeskMate"), minutes, *back)

    def rest(self, minutes):
        from stage3 import win

        self.see(win("whale.exe", "Netflix"), minutes)

    def away(self, minutes):
        from stage3 import show

        if self.probe.title != "DeskMate":  # 문서를 켠 채 입력이 없으면 "읽는 중"이 된다
            show(self.probe, self.desk.blank)
        self.probe.idle = 600.0
        self.run(minutes)

    def app(self):
        from deskmate import web

        # 열린 창은 DeskMate 자신을 뺀 것 (winapi.list_windows 와 같다).
        return web.App(self.store, self.cfg, self.clock, self.opener,
                       lambda: tuple(w for w in self.probe.windows if w.title != "DeskMate"))

    def post(self, route, **form):
        app = self.app()
        headers = {"Host": f"127.0.0.1:{self.cfg.web_port}"}
        body = urlencode({"token": app.token, **form}).encode()
        assert app.handle("POST", route, headers, body)[0] == 303

    def worked(self, minutes=6):
        """report.docx 로 일한 할 일."""
        key = add_todo(self.store, "가짜 보고서 작성")
        start(self.store, key, self.clock)
        self.see(self.desk.report, minutes)
        return key


@pytest.fixture
def flow(tmp_path, data_dir, store, probe, clock):
    return Flow(tmp_path, data_dir, store, probe, clock)


def test_rest_continues(flow):
    """W-1: 6분 + 1분 + 5분 = 10분이 넘어 하던 일이 끝난다."""
    key = flow.worked()
    flow.rest(6)
    flow.own(1)
    assert started(flow.store) == key
    flow.rest(5)
    assert started(flow.store) is None


def test_coach_rest_counts_through(flow):
    """W-1"""
    from deskmate import coach

    flow.rest(6)
    flow.own(3)
    flow.rest(2)
    teller = coach.Coach(flow.store, flow.cfg, flow.clock, notify=lambda m: None, opener=Opener())
    assert teller._context(flow.clock.now(), None).rest_sec == 11 * 60


def test_long_idle_still_asked(flow):
    """W-1"""
    from deskmate import idle_review

    flow.see(flow.desk.report, 1)
    flow.away(70)
    flow.own(2)
    assert idle_review.find_idle_span(flow.store, flow.clock.now(), flow.cfg) is not None
    flow.see(flow.desk.report, 1 / 12)
    assert idle_review.find_idle_span(flow.store, flow.clock.now(), flow.cfg) is not None


def test_away_in_front_of_deskmate(flow, data_dir):
    """W-1"""
    flow.see(flow.desk.report, 1)
    flow.own(1)
    flow.away(2)
    last = flow.store.records_between(flow.clock.now() - timedelta(seconds=10), flow.clock.now())
    assert (last[-1].presence, last[-1].app, last[-1].title) == ("away", "", None)
    assert activity(flow.store)[-1].category == "away"


def _started_from_deskmate(flow, key):
    """notes.pdf 는 전부터 뒤에 열려 있다. DeskMate 를 보며 "시작", 보고서가 열렸다가 바로 닫힌다."""
    flow.own(1, flow.desk.notes)
    flow.post("/start", key=key)
    number = flow.store.launches()[-1]["id"]
    flow.see(flow.desk.report, 0.5, flow.desk.notes)
    flow.own(1, flow.desk.notes)  # 그 사이에 보고서를 닫았다
    flow.see(flow.desk.notes, 12)
    return number


def test_criterion2_measured(flow):
    """W-2"""
    from deskmate import launch_metrics

    key = flow.worked()
    flow.see(flow.desk.blank, 40)
    flow.store.set_state("session_key", "")
    got = launch_metrics.measure(flow.store, _started_from_deskmate(flow, key))
    assert ("file", "report.docx") in got.closed_fast
    assert ("file", "notes.pdf") not in got.added and ("program", "") not in got.added
    assert not got.incomplete


def test_auto_remove_from_deskmate(flow):
    """W-2"""
    from deskmate import env_remove

    key = flow.worked()
    for _ in range(2):
        flow.see(flow.desk.blank, 40)
        flow.store.set_state("session_key", "")
        _started_from_deskmate(flow, key)
    env_remove.update(flow.store, key, flow.clock.now())
    assert ("file", "report.docx") in env_remove.removed(flow.store, key)


def test_resume_after_away_in_window(flow):
    """W-3: 돌아와 처음 만진 것이 DeskMate."""
    from deskmate import launch_metrics

    key = flow.worked()
    flow.away(8)
    assert flow.store.latest_resume_offer() is None
    flow.own(1)
    offer = flow.store.latest_resume_offer()
    assert offer["todo_key"] == key and flow.notified == []
    flow.post("/resume", key=key)
    assert flow.opener.opened == [flow.desk.paths["report.docx"]]
    (launch,) = flow.store.launches()
    assert launch["source"] == "resume"
    flow.see(flow.desk.report, 11)
    assert ("file", "report.docx") in launch_metrics.fronted(flow.store, launch["id"])
    assert flow.store.latest_resume_offer() is None


def test_resume_after_rest(flow):
    """W-3: 쉬다가 DeskMate 를 거쳐 다시 일함. DeskMate 시간도 휴식에 이어 센다."""
    key = flow.worked()
    flow.rest(3)
    flow.own(3)
    assert flow.store.latest_resume_offer() is None  # 휴식 뒤에는 같은 일을 다시 해야 돌아온 것
    flow.see(flow.desk.other, 1)  # 보고서는 닫힌 채
    assert flow.store.latest_resume_offer()["todo_key"] == key


def test_short_away_is_not_a_break(flow):
    """W-3"""
    flow.worked()
    flow.away(1)
    flow.own(8)
    flow.see(flow.desk.report, 1)
    assert flow.store.latest_resume_offer() is None


def test_started_during_break_not_asked_again(flow):
    """W-3: 쉬다가 DeskMate 에서 "시작"."""
    key = flow.worked()
    flow.rest(6)
    flow.own(1)
    flow.post("/start", key=key)
    flow.see(flow.desk.report, 2)
    assert flow.store.latest_resume_offer() is None and flow.notified == []


def test_not_judged_or_sampled(flow):
    """W-4"""
    from deskmate import labels
    from deskmate.judge import Judge

    flow.recorder.judge = Judge(flow.store, flow.cfg)
    flow.see(flow.desk.report, 1)
    began = flow.clock.now()
    flow.own(2)
    flow.away(2)
    assert flow.store.judged_between(began, flow.clock.now()) == []
    assert all(r["app"] for r in labels._eligible(flow.store, flow.cfg))
