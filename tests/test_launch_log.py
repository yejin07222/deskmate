"""43번 대비 — "시작" 기록과 계산.

store.launches() -> [dict(id, ts, source, todo_key)]
store.launch_items(id) -> [dict(set, kind, item, result)]  set: ours | already_open | all_previous
launch_metrics.measure(store, id) -> .added .closed_fast .redo_missed
    .redo_unneeded .ours_unneeded (항목 집합), .incomplete(bool)
"""
import pytest

from conftest import run_ticks
from stage3 import Desk, Opener, add_todo, audio, show, start

REPORT, NOTES, OTHER = ("file", "report.docx"), ("file", "notes.pdf"), ("file", "other.docx")
MUSIC = ("program", "spotify.exe")


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path / "desk")


def _setup(desk, cfg, store, probe, clock):
    """지난번: report, notes 를 앞에 두고, other 는 뒤에만, 음악을 틀었다."""
    recorder = desk.recorder(cfg, store, probe, clock)
    key = add_todo(store)
    start(store, key, clock)
    probe.audio = audio("spotify.exe")
    for window in (desk.report, desk.notes):
        show(probe, window, desk.other, desk.music)
        run_ticks(recorder, clock, 5)
    probe.audio = ()
    clock.advance(3600)
    return recorder, key


def _launch(cfg, store, clock, key, open_windows=(), opener=None):
    from deskmate import launcher

    return launcher.launch(store, cfg, key, clock.now(), open_windows, opener or Opener())


def _sets(store, launch_id):
    sets = {"ours": {}, "already_open": {}, "all_previous": {}}
    for row in store.launch_items(launch_id):
        sets[row["set"]][(row["kind"], row["item"])] = row["result"]
    return sets


def test_launch_is_logged(desk, cfg, store, probe, clock):
    """M-A"""
    _, key = _setup(desk, cfg, store, probe, clock)
    opener = Opener(failing={desk.paths["notes.pdf"]})
    launch_id = _launch(cfg, store, clock, key, (desk.music,), opener)

    (row,) = store.launches()
    assert (row["id"], row["source"], row["todo_key"]) == (launch_id, "start", key)
    sets = _sets(store, launch_id)
    assert sets["ours"] == {REPORT: "ok", NOTES: "failed"}
    assert set(sets["already_open"]) == {MUSIC}
    assert set(sets["all_previous"]) >= {REPORT, NOTES, OTHER, MUSIC}


def test_measure(desk, cfg, store, probe, clock):
    """M-B: notes 는 30초 만에 닫고, 새 파일 하나를 직접 연다."""
    from deskmate import launch_metrics

    recorder, key = _setup(desk, cfg, store, probe, clock)
    launch_id = _launch(cfg, store, clock, key, (desk.blank,))
    extra = desk.window("winword.exe", "extra.docx - Word")

    show(probe, desk.report, desk.notes, desk.music, desk.blank)
    run_ticks(recorder, clock, 6)
    show(probe, desk.report, desk.music, desk.blank)
    run_ticks(recorder, clock, 6)
    show(probe, extra, desk.report, desk.music, desk.blank)
    run_ticks(recorder, clock, 120)

    result = launch_metrics.measure(store, launch_id)
    added = ("file", "extra.docx")
    assert set(result.added) == {added}  # 우리가 연 것, 원래 열려 있던 것은 뺀다
    assert set(result.closed_fast) == {NOTES}
    assert set(result.redo_missed) == {added}
    assert {NOTES, OTHER} <= set(result.redo_unneeded)
    assert REPORT not in result.redo_unneeded
    # 작업 동반 프로그램은 앞에 안 와도 두 방식 모두에서 뺀다
    assert MUSIC not in result.redo_unneeded
    assert set(result.ours_unneeded) == {NOTES}
    assert result.incomplete is False


def test_already_open_companion_is_not_unneeded(desk, cfg, store, probe, clock):
    """M-B: 이미 열려 있어 우리가 열지 않은 작업 동반 프로그램도 뺀다."""
    from deskmate import launch_metrics

    recorder, key = _setup(desk, cfg, store, probe, clock)
    launch_id = _launch(cfg, store, clock, key, (desk.music,))
    show(probe, desk.report, desk.music)
    run_ticks(recorder, clock, 121)

    result = launch_metrics.measure(store, launch_id)
    assert MUSIC not in result.redo_unneeded
    assert MUSIC not in result.ours_unneeded


def test_opened_after_10_minutes_is_not_added(desk, cfg, store, probe, clock):
    """M-B"""
    from deskmate import launch_metrics

    recorder, key = _setup(desk, cfg, store, probe, clock)
    launch_id = _launch(cfg, store, clock, key)
    show(probe, desk.report)
    run_ticks(recorder, clock, 121)
    show(probe, desk.window("winword.exe", "late.docx - Word"), desk.report)
    run_ticks(recorder, clock, 2)

    assert not launch_metrics.measure(store, launch_id).added


@pytest.mark.parametrize("kind", ["pause", "stop"])
def test_incomplete(desk, cfg, store, probe, clock, kind):
    """M-C"""
    from deskmate import control, launch_metrics

    recorder, key = _setup(desk, cfg, store, probe, clock)
    launch_id = _launch(cfg, store, clock, key)
    show(probe, desk.report)
    run_ticks(recorder, clock, 12)
    if kind == "pause":
        control.set_paused(store, True, clock.now())
    else:
        store.add_event(clock.now(), "stop")

    assert launch_metrics.measure(store, launch_id).incomplete is True


# 4단계 — 웹 주소의 측정
@pytest.fixture
def web(tmp_path, cfg, store, probe, clock):
    from stage4 import Web

    return Web(tmp_path / "web", cfg, store, probe, clock)


def _w(name):
    from stage4 import url

    return ("web", url(name))


def _web_setup(web):
    """지난번: a, b 를 앞에 두고, music 은 소리만 냈고, glance 는 스쳤다."""
    from deskmate.models import AudioSource

    web.start()
    web.visit(_w("music")[1], "music")
    web.probe.audio = (AudioSource("whale.exe", "music - Whale"),)
    web.see("a", 3)
    web.probe.audio = ()
    web.see("b", 2)
    web.see("glance", 0.25)
    web.resolve()
    web.close()


def test_web_launch_is_logged(web):
    """M-A"""
    from stage4 import url

    _web_setup(web)
    _, number = web.launch((web.window("a"),), Opener(failing={url("b")}))
    sets = _sets(web.store, number)

    assert sets["ours"][_w("b")] == "failed"
    assert sets["ours"][_w("music")] == "ok"
    assert _w("a") in sets["already_open"] and _w("a") not in sets["ours"]
    assert set(sets["all_previous"]) >= {_w(n) for n in ("a", "b", "glance", "music")}


def test_web_measure(web):
    """M-B: a 만 앞에 두고, 새 주소 하나를 1분 넘게, 하나는 스치듯 본다."""
    from deskmate import launch_metrics

    _web_setup(web)
    _, number = web.launch((web.blank,))
    web.see("a", 2)
    web.see("extra", 2)
    web.see("skim", 0.25)
    web.tab("a", 7)
    web.resolve()
    result = launch_metrics.measure(web.store, number)

    assert {i for i in result.added if i[0] == "web"} == {_w("extra")}
    assert ("program", "whale.exe") not in result.added
    assert {i for i in result.redo_missed if i[0] == "web"} == {_w("extra")}
    assert {i for i in result.ours_unneeded if i[0] == "web"} == {_w("b")}
    assert {_w("b"), _w("glance")} <= set(result.redo_unneeded)
    assert _w("a") not in result.redo_unneeded
    assert _w("music") not in result.redo_unneeded
    assert result.web_unresolved == 0
    assert result.incomplete is False


def test_web_closed_fast_only_when_every_window_closed(web):
    """M-B"""
    from deskmate import launch_metrics

    _web_setup(web)
    _, number = web.launch((web.blank,))
    web.tab("a", 0.5)
    show(web.probe, web.blank)
    web.run(2)
    assert {_w("a"), _w("b")} <= set(launch_metrics.measure(web.store, number).closed_fast)


def test_web_still_open_browser_is_not_closed_fast(web):
    """M-B"""
    from deskmate import launch_metrics

    _web_setup(web)
    _, number = web.launch((web.blank,))
    web.tab("a", 3)
    result = launch_metrics.measure(web.store, number)
    assert not {i for i in result.closed_fast if i[0] == "web"}


def test_web_unresolved_is_counted(web):
    """M-C"""
    from deskmate import launch_metrics

    _web_setup(web)
    _, number = web.launch((web.blank,))
    web.tab("방문 기록에 없는 탭", 2)
    web.resolve()
    assert launch_metrics.measure(web.store, number).web_unresolved == 1


def test_web_sounding_browser_is_not_unneeded_when_not_started_separately(web):
    """M-B: 작업 동반 브라우저는 따로 켜지 않아도 두 방식 모두에서 뺀다."""
    from deskmate import launch_metrics
    from deskmate.models import AudioSource

    web.start()
    web.visit(_w("music")[1], "music")
    web.probe.audio = (AudioSource("whale.exe", "music - Whale"),)
    show(web.probe, web.window("전혀 다른 탭"))
    web.probe.app, web.probe.title = "winword.exe", "report.docx - Word"
    web.run(3)
    web.resolve()
    web.close()
    _, number = web.launch((web.blank,))
    web.probe.app, web.probe.title = "explorer.exe", "바탕 화면"
    web.run(11)
    result = launch_metrics.measure(web.store, number)

    assert ("program", "whale.exe") not in result.redo_unneeded
    assert ("program", "whale.exe") not in result.ours_unneeded
