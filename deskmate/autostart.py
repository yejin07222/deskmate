"""작업 스케줄러에 '로그온하면 감독자 실행' 작업을 만든다."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape

from .config import PROJECT_ROOT

TASK_NAME = "DeskMate"
REVIVE_NAME = "DeskMate-revive"  # 강제 종료 뒤 다시 켠다

_TEMPLATE = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{user}</UserId>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{user}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <Hidden>true</Hidden>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <RestartOnFailure>
      <Interval>PT1M</Interval>
      <Count>999</Count>
    </RestartOnFailure>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{command}</Command>
      <Arguments>-m deskmate supervise</Arguments>
      <WorkingDirectory>{directory}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def build_task_xml(pythonw, project_dir, user) -> str:
    return _TEMPLATE.format(command=escape(str(pythonw)), directory=escape(str(project_dir)),
                            user=escape(user))


def build_revive_xml(pythonw, project_dir, user) -> str:
    """같은 작업에서 시작 조건만 5분 반복으로, 인자에 --revive 를 붙인다."""
    xml = build_task_xml(pythonw, project_dir, user)
    head, rest = xml.split("<Triggers>")
    tail = rest.split("</Triggers>")[1]
    trigger = """<Triggers>
    <TimeTrigger>
      <Repetition>
        <Interval>PT5M</Interval>
      </Repetition>
      <StartBoundary>2026-01-01T00:00:00</StartBoundary>
      <Enabled>true</Enabled>
    </TimeTrigger>
  </Triggers>"""
    return (head + trigger + tail).replace("-m deskmate supervise", "-m deskmate supervise --revive")


def _schtasks(*args):
    return subprocess.run(["schtasks.exe", *args], capture_output=True, text=True,
                          errors="replace")


def install_autostart():
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not pythonw.exists():
        raise RuntimeError(f"pythonw.exe 가 없음 (윈도우 파이썬으로 실행해야 함): {pythonw}")
    user = f"{os.environ['USERDOMAIN']}\\{os.environ['USERNAME']}"
    with tempfile.TemporaryDirectory() as folder:
        xml = Path(folder) / "task.xml"
        for name, build in ((TASK_NAME, build_task_xml), (REVIVE_NAME, build_revive_xml)):
            xml.write_text(build(pythonw, PROJECT_ROOT, user), encoding="utf-16")
            result = _schtasks("/Create", "/TN", name, "/XML", str(xml), "/F")
            if result.returncode != 0:
                break
        return result


def uninstall_autostart():
    first, second = [_schtasks("/Delete", "/TN", name, "/F") for name in (TASK_NAME, REVIVE_NAME)]
    return first if first.returncode != 0 else second


def autostart_status():
    first, second = [_schtasks("/Query", "/TN", name) for name in (TASK_NAME, REVIVE_NAME)]
    return subprocess.CompletedProcess(
        first.args, first.returncode or second.returncode,
        first.stdout + second.stdout, first.stderr + second.stderr)
