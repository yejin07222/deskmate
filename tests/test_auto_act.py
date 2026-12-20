"""틀려도 손해 없는 일은 바로 하기 (PLAN.md ⑪-1). 가짜 데이터만. 실제 실행·알림은 없다.

약속:
- autos.line(store, now) -> str, autos.cancel(store, now, interval_sec) -> bool
- protocol.cancel_url(registry) -> "deskmate-cancel:" | None
- notify.show_toast(url, body, title, cancel=None)
- python -m deskmate cancel
"""
import runpy
import sys
from datetime import timedelta

import pytest

from conftest import ROOT, T0, run_ticks
from stage3 import Opener, add_todo, front, start, started, win
from stage5 import config, routine_row, rows, seed_activity

WORK = dict(work_hours=("14:00-18:00",), class_times=())
NAMED = ("winword.exe", "가짜 보고서 작성 - Word")


def level(store, value):
    from deskmate import coach

    coach.set_level(store, value)


def watch(store, data_dir, clock, windows=(), **cfg):
    from deskmate import coach

    opener, sent = Opener(), []
    made = coach.Coach(store, config(data_dir, **cfg), clock, sent.append, opener,
                       list_windows=lambda: windows)
    return made, opener, sent


def decisions(data_dir):
    return [tuple(r) for r in rows(data_dir, "decisions", "action, reason")]


def cancel(store, clock):
    from deskmate import autos

    return autos.cancel(store, clock.now(), 5)


def outcomes(store):
    from deskmate import intervention_metrics

    return intervention_metrics.suggestion_outcomes(store)


# ---- 오늘 계획 ----

def planned(store, data_dir, clock):
    """14:00 줄이 확정된 상태로 14:00 으로 간다."""
    from deskmate import plan, todos

    key = todos.add(store, "가짜 기말", (T0 + timedelta(days=1)).strftime("%Y-%m-%dT23:59"))
    cfg = config(data_dir, **WORK)
    items = plan.build(store, cfg, clock.now(), todos.list_todos(store, now=clock.now()))
    store.save_day_plan(str(T0.date()), 0, "accepted", items)
    clock.advance(4 * 3600)
    return key


@pytest.mark.parametrize("value", ["normal", "strict"])
def test_plan_starts(store, data_dir, clock, value):
    """1"""
    from deskmate import session

    level(store, value)
    key = planned(store, data_dir, clock)
    made, _, sent = watch(store, data_dir, clock, **WORK)
    made.tick()
    assert started(store) == key
    assert "가짜 기말 켰음 · [취소]" in sent and "가짜 기말 할 시간이에요" not in sent
    assert [r["source"] for r in store.launches()] == ["plan"]
    assert ("open", f"계획 시각이라 자동으로 켬: {key}") in decisions(data_dir)
    assert session.cancelable(store, clock.now()) == key
    clock.advance(60)
    made.tick()
    assert len(store.launches()) == 1


@pytest.mark.parametrize("value, busy", [("quiet", False), ("normal", True)])
def test_plan_only_alerts(store, data_dir, clock, value, busy):
    """1"""
    level(store, value)
    key = planned(store, data_dir, clock)
    other = None
    if busy:
        other = add_todo(store)
        start(store, other, clock)
    made, _, sent = watch(store, data_dir, clock, **WORK)
    made.tick()
    assert "가짜 기말 할 시간이에요" in sent and not any("켰음" in m for m in sent)
    assert started(store) == other != key and store.launches() == []


def test_plan_not_counted_as_start(store, data_dir, clock):
    """7"""
    from deskmate import evaluate

    level(store, "normal")
    planned(store, data_dir, clock)
    watch(store, data_dir, clock, **WORK)[0].tick()
    assert len(store.launches()) == 1
    got = evaluate.report(store, config(data_dir), clock.now() + timedelta(minutes=11))
    assert got["environment"]["launches"] == 0


def test_cancel_plan_start(store, data_dir, clock):
    """4"""
    level(store, "normal")
    key = planned(store, data_dir, clock)
    watch(store, data_dir, clock, **WORK)[0].tick()
    clock.advance(20)
    seed_activity(store, clock.now(), 0.25, "task", key)
    assert cancel(store, clock) is True
    assert started(store) is None and store.launches() == []
    assert store.task_ticks(key, clock.now()) == []
    assert ("cancel_start", f"자동으로 켠 것 취소: {key}") in decisions(data_dir)
    assert cancel(store, clock) is False


# ---- 반복 일 ----

def game(store, tmp_path, **values):
    exe = tmp_path / "fakegame.exe"
    exe.write_text("")
    window = win("fakegame.exe", "가짜 게임", str(exe))
    store.add_routine(routine_row(id=1, value="fakegame.exe", **values))
    store.track_windows([(window, None)], T0 - timedelta(days=1), 15)
    store.track_windows([], T0 - timedelta(days=1) + timedelta(seconds=5), 15)
    return window


def test_confirmed_routine_opens_without_choosing(store, data_dir, clock, tmp_path):
    """2"""
    level(store, "normal")
    game(store, tmp_path)
    seed_activity(store, clock.now() + timedelta(seconds=5), 1, "rest")
    made, opener, sent = watch(store, data_dir, clock)
    made.tick()
    assert len(opener.opened) == 1 and sent == ["fakegame 켰음 · [취소]"]
    assert ("open", "자동으로 켜기: routine:1") in decisions(data_dir)
    clock.advance(60)
    made.tick()
    assert len(opener.opened) == 1 and len(sent) == 1


def test_cancel_routine(store, data_dir, clock, tmp_path):
    """4: 타이머가 없는 반복 일은 표시와 기록만."""
    from deskmate import coach, decide

    level(store, "normal")
    game(store, tmp_path)
    made, _, _ = watch(store, data_dir, clock)
    made.tick()
    clock.advance(30)
    assert cancel(store, clock) is True
    assert [s["reaction"] for s in store.suggestions()] == ["cancelled"]
    clock.advance(20 * 60)
    made.tick()  # 15분 뒤에도 무시·수락으로 바뀌지 않는다
    assert [s["reaction"] for s in store.suggestions() if s["target"] == "routine:1"] == [
        "cancelled"]
    got = outcomes(store)
    assert got["total"] == 0 and got["cancelled"] == 1
    assert ("cancel_start", "자동으로 켠 것 취소: routine:1") in decisions(data_dir)
    past = tuple(decide.Past(clock.now(), "routine", "routine", "routine:1", "open",
                             "cancelled", clock.now(), "sent") for _ in range(5))
    context = coach.Coach(store, config(data_dir), clock, print, Opener())._context(
        clock.now(), None)
    from dataclasses import replace

    assert decide.tendency(replace(context, past=past), "routine", "routine:1") == decide.BASE


def test_cancel_todo_routine(store, data_dir, clock):
    """4"""
    level(store, "normal")
    key = add_todo(store)
    store.add_routine(routine_row(id=1, kind="todo", value=key))
    made, _, sent = watch(store, data_dir, clock)
    made.tick()
    assert started(store) == key and sent == ["가짜 보고서 작성 켰음 · [취소]"]
    clock.advance(30)
    assert cancel(store, clock) is True
    assert started(store) is None and store.launches() == []
    assert outcomes(store)["total"] == 0


# ---- 1분 자동 시작 ----

@pytest.mark.parametrize("value", ["normal", "strict"])
def test_auto_start_after_one_minute(store, data_dir, probe, clock, recorder, value):
    """3"""
    level(store, value)
    key = add_todo(store)
    front(probe, *NAMED)
    run_ticks(recorder, clock, 12)
    assert started(store) is None
    run_ticks(recorder, clock, 1)
    assert started(store) == key
    made, _, sent = watch(store, data_dir, clock)
    made.tick()
    made.tick()
    assert sent.count("가짜 보고서 작성 켰음 · [취소]") == 1
    assert ("auto_start", "1분 넘게 같은 할 일로 분류됨") in decisions(data_dir)


def test_quiet_keeps_five_minutes(store, probe, clock, recorder):
    """3"""
    from deskmate import autos

    add_todo(store)
    front(probe, *NAMED)
    run_ticks(recorder, clock, 60)
    assert started(store) is None
    run_ticks(recorder, clock, 1)
    assert started(store) is not None and autos.line(store, clock.now()) == ""


def auto_started(store, probe, clock, recorder, title="가짜 보고서 작성"):
    level(store, "normal")
    key = add_todo(store, title)
    front(probe, "winword.exe", f"{title} - Word")
    run_ticks(recorder, clock, 13)
    assert started(store) == key
    return key


def test_cancel_auto_start(store, probe, clock, recorder):
    """4"""
    from deskmate import session

    key = auto_started(store, probe, clock, recorder)
    assert session.cancelable(store, clock.now()) == key
    assert cancel(store, clock) is True
    assert started(store) is None and store.task_ticks(key, clock.now()) == []
    run_ticks(recorder, clock, 30)
    assert started(store) is None  # 바로 다시 잡지 않는다


def test_cancel_expires(store, probe, clock, recorder):
    """4"""
    key = auto_started(store, probe, clock, recorder)
    clock.advance(301)
    assert cancel(store, clock) is False and started(store) == key


# ---- 알림과 미니 아이콘 ----

@pytest.mark.parametrize("title", ["가짜 보고서 작성", "가짜 아주 아주 긴 이름의 과제 보고서 작성"])
def test_line_for_thirty_seconds(store, probe, clock, recorder, title):
    """5"""
    from deskmate import autos, mini

    auto_started(store, probe, clock, recorder, title)
    line = autos.line(store, clock.now())
    assert line.endswith(" 켰음 · [취소]") and len(line) <= mini.LINE_MAX
    assert line.startswith(title[:5]) and mini.label_text(store, clock.now()) == line
    clock.advance(31)
    assert autos.line(store, clock.now()) == ""


class Registry:
    def __init__(self):
        self.values = {}

    def set(self, key, name, value):
        self.values[key, name] = value

    def get(self, key, name):
        return self.values.get((key, name))

    def delete(self, key):
        self.values = {k: v for k, v in self.values.items()
                       if k[0] != key and not k[0].startswith(key + "\\")}


def test_cancel_address(monkeypatch):
    """6"""
    from deskmate import __main__, protocol

    registry = Registry()
    assert protocol.cancel_url(registry) is None
    protocol.register(registry, "p.exe", "s.pyw")
    command = registry.get(r"Software\Classes\deskmate-cancel\shell\open\command", "")
    assert command == '"p.exe" "s.pyw" cancel' and "%1" not in command
    assert protocol.cancel_url(registry) == "deskmate-cancel:"
    protocol.unregister(registry)
    assert registry.values == {}

    called = []
    monkeypatch.setattr(__main__, "main", lambda argv=None: called.append(argv) or 0)
    script = str(ROOT / "scripts" / "open_window.pyw")
    for args in (["cancel"], [], ["x"]):
        monkeypatch.setattr(sys, "argv", [script, *args])
        runpy.run_path(script)
    assert called == [["cancel"], ["open"], ["open"]]


@pytest.mark.parametrize("button", ["deskmate-cancel:", None])
def test_toast_button(monkeypatch, button):
    """6"""
    from deskmate import notify

    seen = []
    monkeypatch.setattr(notify.subprocess, "run", lambda *a, **k: seen.append(k["env"]))
    notify.show_toast("deskmate://open", "가짜 켰음 · [취소]", cancel=button)
    assert seen[0].get("DM_CANCEL", "") == (button or "")


def test_cancel_command(store, data_dir, tmp_path, probe, clock, recorder, monkeypatch):
    """6"""
    from deskmate import __main__

    auto_started(store, probe, clock, recorder)
    path = tmp_path / "cancel.toml"
    path.write_text(f"data_dir = '{data_dir}'\n", encoding="utf-8")
    monkeypatch.setattr(__main__, "CONFIG_PATH", path)
    monkeypatch.setattr(__main__, "SystemClock", lambda: clock)
    assert __main__.main(["cancel"]) == 0
    assert started(store) is None
