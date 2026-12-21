"""소리 내는 프로그램 조회. 거르기와 제목 붙이기는 순수 함수, AudioProbe 만 윈도우 전용."""
from dataclasses import dataclass

from .models import AudioSource


@dataclass(frozen=True)
class RawAudioSession:
    pid: int
    exe: str
    state_active: bool
    muted: bool
    peak: float


def select_playing(raw_sessions, peak_threshold) -> list[RawAudioSession]:
    return [s for s in raw_sessions
            if s.state_active and not s.muted and s.peak > peak_threshold
            and s.pid != 0 and s.exe and s.exe.lower() != "systemsounds"]


def resolve_titles(playing, window_titles_by_pid, window_titles_by_exe) -> tuple[AudioSource, ...]:
    """두 조회 함수는 제목이 없으면 None 을 돌려준다."""
    pids_by_exe = {}
    for session in playing:
        pids_by_exe.setdefault(session.exe.lower(), []).append(session.pid)
    sources = []
    for exe, pids in sorted(pids_by_exe.items()):
        title = next((t for t in map(window_titles_by_pid, pids) if t), None)
        sources.append(AudioSource(exe, title or window_titles_by_exe(exe) or None))
    return tuple(sources)


class AudioProbe:
    """기본 출력 장치의 세션을 pycaw 로 읽는다."""

    def __init__(self, peak_threshold, window_titles, on_error=lambda error: None):
        """window_titles() -> (pid별 제목 dict, exe별 제목 dict)."""
        self.peak_threshold = peak_threshold
        self.window_titles = window_titles
        self.on_error = on_error

    def _sessions(self):
        import comtypes
        from pycaw.pycaw import AudioUtilities, IAudioMeterInformation

        comtypes.CoInitialize()
        try:
            result = []
            for session in AudioUtilities.GetAllSessions():
                try:
                    if session.Process is None:
                        continue
                    meter = session._ctl.QueryInterface(IAudioMeterInformation)
                    result.append(RawAudioSession(
                        pid=session.ProcessId,
                        exe=session.Process.name().lower(),
                        state_active=int(session.State) == 1,
                        muted=bool(session.SimpleAudioVolume.GetMute()),
                        peak=meter.GetPeakValue()))
                except Exception as e:  # 세션이 조회 도중 사라질 수 있다
                    self.on_error(e)
            return result
        finally:
            comtypes.CoUninitialize()

    def sources(self) -> tuple[AudioSource, ...]:
        try:
            playing = select_playing(self._sessions(), self.peak_threshold)
            if not playing:
                return ()
            by_pid, by_exe = self.window_titles()
            return resolve_titles(playing, by_pid.get, by_exe.get)
        except Exception as e:  # 장치 없음, COM 오류: 소리 없이 계속 기록한다
            self.on_error(e)
            return ()
