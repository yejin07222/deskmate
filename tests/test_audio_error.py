"""요구사항 46 — audio_error 기록에 프로그램 이름이 남지 않는다. 가짜 단어만 쓴다."""
from conftest import T0, db_bytes


def test_audio_error_keeps_only_exception_type(cfg, data_dir, monkeypatch):
    from deskmate import __main__, winapi
    from deskmate.audio import AudioProbe
    from deskmate.recorder import Recorder, SystemClock
    from deskmate.store import Store

    class NoSuchProcess(Exception):
        pass

    class NoHotkeys:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            pass

        def stop(self):
            pass

    def broken_sessions(self):
        raise NoSuchProcess("process no longer exists (pid=1, name='SecretApp.exe')")

    def run_once(self, stop):
        """실제 기록 루프 대신 소리 조회만 한 번 한다."""
        assert self.probe.audio_probe.sources() == ()
        return 0

    # 실제 윈도우 API 와 실행 중인 기록기를 건드리지 않는다.
    monkeypatch.setattr(winapi, "acquire_single_instance", lambda name: True)
    monkeypatch.setattr(winapi, "HotkeyListener", NoHotkeys)
    monkeypatch.setattr(winapi, "TrayIcon", NoHotkeys, raising=False)  # 실제 아이콘을 띄우지 않는다
    monkeypatch.setattr(__main__, "_start_web", lambda *args: None)  # 실제 포트를 열지 않는다
    monkeypatch.setattr(AudioProbe, "_sessions", broken_sessions)
    monkeypatch.setattr(Recorder, "run", run_once)
    monkeypatch.setattr(SystemClock, "now", lambda self: T0)

    assert __main__._run(cfg) == 0

    store = Store.open(data_dir)
    events = store.events_between(T0, T0, kind="audio_error")
    store.close()

    assert [e.detail for e in events] == ["NoSuchProcess"]
    assert b"secretapp" not in db_bytes(data_dir).lower()
