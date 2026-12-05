"""트레이 아이콘의 메뉴와 동작. 윈도우 호출은 winapi.TrayIcon 에 있다."""
from . import control, images

OPEN, PAUSE = 1, 2  # 0 은 "메뉴에서 아무것도 고르지 않음"


class Controls:
    def __init__(self, store, clock, open_page):
        self.store = store
        self.clock = clock
        self.open_page = open_page  # 페이지 서버가 없으면 None

    def menu(self) -> list[tuple[int, str, bool]]:
        """(명령, 이름, 켜짐)."""
        pause = "다시 시작" if control.is_paused(self.store) else "일시정지"
        return [(OPEN, "할 일 열기", self.open_page is not None), (PAUSE, pause, True)]

    def icon(self) -> str:
        """assets/icons/ 의 이름. 일시정지가 공부 모드보다 앞선다."""
        if control.is_paused(self.store):
            return "tray_pause"
        return "tray_study" if control.is_hand_study(self.store) else "tray_rec"

    def icon_file(self):
        """사용자가 넣은 아이콘의 경로. 없으면 None."""
        path = images.app_path(self.store.icons_dir, self.icon().removeprefix("tray_"))
        return path if path.is_file() else None

    def run(self, command):
        if command == OPEN and self.open_page is not None:
            self.open_page()
        elif command == PAUSE:
            control.set_paused(self.store, not control.is_paused(self.store), self.clock.now())
