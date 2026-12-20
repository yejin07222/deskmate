"""알림을 누르면 앱 창이 열리게 deskmate: 주소를 내 계정(HKCU)에만 등록한다."""
ROOT = r"Software\Classes\deskmate"
_COMMAND = ROOT + r"\shell\open\command"
URL = "deskmate://open"
CANCEL_ROOT = r"Software\Classes\deskmate-cancel"
_CANCEL_COMMAND = CANCEL_ROOT + r"\shell\open\command"
CANCEL_URL = "deskmate-cancel:"
STUDY_ROOT = r"Software\Classes\deskmate-study"
_STUDY_COMMAND = STUDY_ROOT + r"\shell\open\command"
STUDY_URL = "deskmate-study:"


class Registry:
    """HKCU 아래만 읽고 쓴다. 윈도우에서만 동작한다."""

    def set(self, key, name, value):
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as handle:
            winreg.SetValueEx(handle, name, 0, winreg.REG_SZ, value)

    def get(self, key, name):
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                return winreg.QueryValueEx(handle, name)[0]
        except (ImportError, OSError):
            return None

    def delete(self, key):
        """아래 키까지 지운다. 없으면 아무것도 안 한다."""
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                children = [winreg.EnumKey(handle, i)
                            for i in range(winreg.QueryInfoKey(handle)[0])]
        except FileNotFoundError:
            return
        for child in children:
            self.delete(f"{key}\\{child}")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)


def register(registry, pythonw, script):
    registry.set(ROOT, "", "URL:DeskMate")
    registry.set(ROOT, "URL Protocol", "")
    # 주소의 글자("%1")는 넘기지 않는다. 누가 만든 주소든 창을 여는 일만 한다.
    registry.set(_COMMAND, "", f'"{pythonw}" "{script}"')
    # 알림의 [취소]. 주소의 글자는 넘기지 않고, 방금 자동으로 켠 것만 취소한다.
    registry.set(CANCEL_ROOT, "", "URL:DeskMate cancel")
    registry.set(CANCEL_ROOT, "URL Protocol", "")
    registry.set(_CANCEL_COMMAND, "", f'"{pythonw}" "{script}" cancel')
    registry.set(STUDY_ROOT, "", "URL:DeskMate study mode")
    registry.set(STUDY_ROOT, "URL Protocol", "")
    registry.set(_STUDY_COMMAND, "", f'"{pythonw}" "{script}" study-on')


def unregister(registry):
    registry.delete(ROOT)
    registry.delete(CANCEL_ROOT)
    registry.delete(STUDY_ROOT)


def cancel_url(registry) -> str | None:
    """알림 버튼이 부를 주소. 등록이 없으면 None."""
    return CANCEL_URL if registry.get(_CANCEL_COMMAND, "") else None


def study_url(registry) -> str | None:
    """"공부 모드 껐음"의 [다시 켜기]."""
    return STUDY_URL if registry.get(_STUDY_COMMAND, "") else None


def url(registry, page_url) -> str:
    """알림이 열 주소. 등록이 없으면 브라우저 탭."""
    return URL if registry.get(_COMMAND, "") else page_url
