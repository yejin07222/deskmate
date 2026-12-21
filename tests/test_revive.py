"""요구사항 9 — 강제 종료 뒤 자동 복구와 감시 로그. 실제 작업과 프로세스는 없다."""
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from types import SimpleNamespace

import pytest

NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}


def test_revive_task_xml():
    from deskmate.autostart import build_revive_xml

    xml = build_revive_xml(r"C:\Py\pythonw.exe", r"C:\proj\deskmate", r"PC\user")
    root = ET.fromstring(re.sub(r"^\s*<\?xml.*?\?>", "", xml))
    assert root.findtext(".//t:TimeTrigger/t:Repetition/t:Interval", namespaces=NS) == "PT5M"
    assert root.findtext(".//t:Exec/t:Arguments", namespaces=NS) == "-m deskmate supervise --revive"


def test_install_and_uninstall_both_tasks(monkeypatch, tmp_path):
    from deskmate import autostart

    calls = []

    def fake(*args):
        calls.append((args[0], args[2]))
        return subprocess.CompletedProcess(args, 0, "", "")

    (tmp_path / "pythonw.exe").write_text("")
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python.exe"))
    monkeypatch.setenv("USERDOMAIN", "PC")
    monkeypatch.setenv("USERNAME", "user")
    monkeypatch.setattr(autostart, "_schtasks", fake)

    assert autostart.install_autostart().returncode == 0
    assert autostart.uninstall_autostart().returncode == 0
    assert calls == [("/Create", "DeskMate"), ("/Create", "DeskMate-revive"),
                     ("/Delete", "DeskMate"), ("/Delete", "DeskMate-revive")]


@pytest.fixture
def supervise(monkeypatch, tmp_path):
    from deskmate import __main__, supervisor, winapi
    from deskmate.store import Store

    spawned = []
    monkeypatch.setattr(__main__, "load_config", lambda path: SimpleNamespace(data_dir=tmp_path))
    monkeypatch.setattr(winapi, "acquire_single_instance", lambda name: True)
    monkeypatch.setattr(supervisor, "run_supervised", lambda cmd, **kw: spawned.append(cmd))

    def run(*args):
        assert __main__.main(["supervise", *args]) == 0
        return len(spawned)

    return run, lambda: Store.open(tmp_path)


def test_revive_respects_user_stop(supervise):
    from deskmate import control

    run, open_store = supervise
    assert run("--revive") == 1
    store = open_store()
    control.request_stop(store)
    control.clear_stop_request(store)  # 기록기가 끝나며 중지 신호를 지워도 표시는 남는다
    store.close()
    assert run("--revive") == 1
    assert run() == 2
    assert run("--revive") == 3


def test_supervisor_log(tmp_path):
    from deskmate.supervisor import run_supervised

    codes, lines = [1, 0], []
    run_supervised(["fake"], spawn=lambda cmd: SimpleNamespace(wait=lambda: codes.pop(0)),
                   sleep=lambda s: None, log=lines.append)
    assert lines == ["기록기 시작", "기록기 종료 코드 1", "1초 뒤 재시작",
                     "기록기 시작", "기록기 종료 코드 0"]
