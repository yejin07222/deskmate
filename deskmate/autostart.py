"""작업 스케줄러에 '로그온하면 감독자 실행' 작업을 만든다."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape

from .config import PROJECT_ROOT

TASK_NAME = "DeskMate"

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
        xml.write_text(build_task_xml(pythonw, PROJECT_ROOT, user), encoding="utf-16")
        return _schtasks("/Create", "/TN", TASK_NAME, "/XML", str(xml), "/F")


def uninstall_autostart():
    return _schtasks("/Delete", "/TN", TASK_NAME, "/F")


def autostart_status():
    return _schtasks("/Query", "/TN", TASK_NAME)
