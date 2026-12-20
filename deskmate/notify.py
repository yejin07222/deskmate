"""윈도우 알림 하나. 누르면 로컬 페이지가 열린다."""
import base64
import os
import subprocess
import threading

_BASE = r"Software\Microsoft\Windows\CurrentVersion"
_APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"

# 글자는 명령 문자열에 끼워 넣지 않고 환경 변수로 받는다.
_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType=WindowsRuntime]
$x = New-Object Windows.Data.Xml.Dom.XmlDocument
$x.LoadXml('<toast activationType="protocol" launch="x" duration="long"><visual><binding template="ToastGeneric"><text/><text/></binding></visual></toast>')
$x.DocumentElement.SetAttribute('launch', $env:DM_URL)
$t = $x.GetElementsByTagName('text')
[void]$t.Item(0).AppendChild($x.CreateTextNode($env:DM_TITLE))
[void]$t.Item(1).AppendChild($x.CreateTextNode($env:DM_BODY))
if ($env:DM_CANCEL) {
  $a = $x.CreateElement('actions')
  $b = $x.CreateElement('action')
  $b.SetAttribute('content', $env:DM_LABEL)
  $b.SetAttribute('activationType', 'protocol')
  $b.SetAttribute('arguments', $env:DM_CANCEL)
  [void]$a.AppendChild($b)
  [void]$x.DocumentElement.AppendChild($a)
}
$n = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('""" + _APP_ID + r"""')
$n.Show([Windows.UI.Notifications.ToastNotification]::new($x))
"""


def _read_registry(key, name):
    """HKCU 값. 없거나 윈도우가 아니면 None."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            return winreg.QueryValueEx(handle, name)[0]
    except (ImportError, OSError):
        return None


def toasts_enabled(read=_read_registry) -> bool:
    """전체 알림이나 알림을 보내는 앱의 알림이 꺼져 있으면 False. 방해 금지는 알 수 없다."""
    settings = _BASE + r"\Notifications\Settings"
    values = (read(_BASE + r"\PushNotifications", "ToastEnabled"),
              read(settings, "NOC_GLOBAL_SETTING_TOASTS_ENABLED"),
              read(settings + "\\" + _APP_ID, "Enabled"))
    return 0 not in values


def show_toast(url: str, body: str, title: str = "DeskMate", cancel: str | None = None,
               label: str = "취소"):
    """실패하면 OSError 또는 subprocess 오류."""
    encoded = base64.b64encode(_SCRIPT.encode("utf-16-le")).decode()
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        env={**os.environ, "DM_URL": url, "DM_TITLE": title, "DM_BODY": body,
             "DM_CANCEL": cancel or "", "DM_LABEL": label},
        capture_output=True, timeout=30, check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def show_toast_async(url, body, on_error):
    """기록을 멈추지 않게 따로 보낸다."""
    def run():
        try:
            show_toast(url, body)
        except Exception as e:
            on_error(e)

    threading.Thread(target=run, daemon=True).start()
