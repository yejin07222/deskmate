"""윈도우 미디어 정보에서 재생 중인 브라우저 제목 읽기. 못 읽어도 예외를 올리지 않는다."""
import threading

from .models import MediaSession

_PLAYING = 4


def browser_of(app_id: str) -> str | None:
    name = app_id.casefold()
    return next((f"{b}.exe" for b in ("whale", "chrome") if b in name), None)


def read_winrt() -> list[tuple[str, str]]:
    """재생 중인 세션의 (앱 ID, 제목). 브라우저가 아닌 앱의 제목은 읽지 않는다."""
    import asyncio

    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as Manager)

    async def read():
        found = []
        for session in (await Manager.request_async()).get_sessions():
            app_id = session.source_app_user_model_id
            if browser_of(app_id) and int(session.get_playback_info().playback_status) == _PLAYING:
                properties = await session.try_get_media_properties_async()
                found.append((app_id, properties.title))
        return found

    return asyncio.run(read())


class MediaReader:
    """멈춰도 틱을 막지 않게 별도 스레드에서 시간 제한을 두고 읽는다."""

    def __init__(self, read=read_winrt, timeout_sec=2.0, on_error=lambda error: None):
        self.read = read
        self.timeout = timeout_sec
        self.on_error = on_error
        self.error = ""  # 마지막 읽기 실패의 예외 종류
        self._thread = None
        self._lock = threading.Lock()  # 기록 루프와 웹 페이지가 함께 부른다

    def sessions(self) -> tuple[MediaSession, ...]:
        with self._lock:
            try:
                found = self._read()
            except Exception as e:
                self.error = type(e).__name__
                self.on_error(e)
                return ()
            self.error = ""
        return tuple(MediaSession(browser_of(app_id), title)
                     for app_id, title in found if browser_of(app_id) and title)

    def _read(self):
        if self._thread is not None and self._thread.is_alive():
            raise TimeoutError  # 지난번 읽기가 아직 멈춰 있으면 스레드를 더 만들지 않는다
        result = {}

        def work():
            try:
                result["found"] = self.read()
            except BaseException as e:
                result["error"] = e

        self._thread = threading.Thread(target=work, daemon=True)
        self._thread.start()
        self._thread.join(self.timeout)
        if self._thread.is_alive():
            raise TimeoutError
        if "error" in result:
            raise result["error"]
        return result["found"]
