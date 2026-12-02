"""요구사항 51 — 윈도우 알림이 꺼져 있으면 알아채고 status 에 경고한다 (51-C).

notify.toasts_enabled(read=(HKCU 아래 키, 값 이름) -> int | None) -> bool
"""
import pytest

PUSH = r"Software\Microsoft\Windows\CurrentVersion\PushNotifications"
SETTINGS = r"Software\Microsoft\Windows\CurrentVersion\Notifications\Settings"
APP = (SETTINGS + "\\{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}"
       r"\WindowsPowerShell\v1.0\powershell.exe")
GLOBAL = (SETTINGS, "NOC_GLOBAL_SETTING_TOASTS_ENABLED")


@pytest.mark.parametrize("values, enabled", [
    ({}, True),
    ({(PUSH, "ToastEnabled"): 1}, True),
    ({(PUSH, "ToastEnabled"): 0}, False),
    ({GLOBAL: 0}, False),
    ({(APP, "Enabled"): 0}, False),
])
def test_toasts_enabled(values, enabled):
    from deskmate import notify

    assert notify.toasts_enabled(lambda key, name: values.get((key, name))) is enabled


@pytest.mark.parametrize("enabled", [True, False])
def test_status_warns_when_off(cfg, store, capsys, monkeypatch, enabled):
    from deskmate import __main__, notify

    monkeypatch.setattr(notify, "toasts_enabled", lambda *args: enabled)
    __main__._status(cfg, store)

    assert ("알림이 꺼져" in capsys.readouterr().out) is not enabled
