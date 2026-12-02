"""요구사항 2 — 소리 내는 프로그램 고르기와 창 제목 붙이기."""


def _playing(sessions, titles_by_pid, titles_by_exe, threshold):
    from deskmate.audio import resolve_titles, select_playing

    playing = select_playing(sessions, threshold)
    return resolve_titles(playing, titles_by_pid.get, titles_by_exe.get)


def test_only_audible_sessions_with_titles(cfg):
    """①②만 남고 무음 ③, 뮤트 ④는 빠진다. 읽을 수 없는 제목은 None."""
    from deskmate.audio import RawAudioSession

    sessions = [
        RawAudioSession(pid=10, exe="spotify.exe", state_active=True, muted=False, peak=0.5),
        RawAudioSession(pid=20, exe="chrome.exe", state_active=True, muted=False, peak=0.3),
        RawAudioSession(pid=30, exe="vlc.exe", state_active=True, muted=False, peak=0.0),
        RawAudioSession(pid=40, exe="teams.exe", state_active=True, muted=True, peak=0.4),
    ]
    result = _playing(sessions, {10: "가수 - 곡", 30: "영상", 40: "회의"}, {},
                      cfg.audio_peak_threshold)

    assert [(a.app, a.title) for a in result] == [
        ("chrome.exe", None), ("spotify.exe", "가수 - 곡")]


def test_no_sound_gives_nothing(cfg):
    from deskmate.audio import RawAudioSession

    sessions = [RawAudioSession(pid=30, exe="vlc.exe", state_active=True, muted=False, peak=0.0)]
    assert len(_playing(sessions, {30: "영상"}, {}, cfg.audio_peak_threshold)) == 0
