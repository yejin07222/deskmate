"""아이콘 그림을 고르는 윈도우 "열기" 창 (PLAN.md ⑩-10).

Edge 는 창 너비가 400(논리 픽셀)보다 좁으면 파일 칸의 창을 막는다. 앱 창은 360 이라,
파일 고르기는 DeskMate 가 직접 띄운다. 주인 창은 DeskMate 앱 창(열려 있는 동안 앱 창을 누를 수 없다).
"""
import ctypes
import threading
import time
from ctypes import wintypes

_OFN_FILEMUSTEXIST, _OFN_PATHMUSTEXIST = 0x1000, 0x800
_OFN_NOCHANGEDIR, _OFN_EXPLORER, _OFN_HIDEREADONLY = 0x8, 0x80000, 0x4
_COINIT_APARTMENTTHREADED = 0x2
_FILTER = "그림 (png, jpg)\0*.png;*.jpg;*.jpeg\0"
_PATH_LEN = 1024


class _OPENFILENAMEW(ctypes.Structure):
    _fields_ = [("lStructSize", wintypes.DWORD), ("hwndOwner", wintypes.HWND),
                ("hInstance", wintypes.HINSTANCE), ("lpstrFilter", wintypes.LPCWSTR),
                ("lpstrCustomFilter", wintypes.LPWSTR), ("nMaxCustFilter", wintypes.DWORD),
                ("nFilterIndex", wintypes.DWORD), ("lpstrFile", wintypes.LPWSTR),
                ("nMaxFile", wintypes.DWORD), ("lpstrFileTitle", wintypes.LPWSTR),
                ("nMaxFileTitle", wintypes.DWORD), ("lpstrInitialDir", wintypes.LPCWSTR),
                ("lpstrTitle", wintypes.LPCWSTR), ("Flags", wintypes.DWORD),
                ("nFileOffset", wintypes.WORD), ("nFileExtension", wintypes.WORD),
                ("lpstrDefExt", wintypes.LPCWSTR), ("lCustData", wintypes.LPARAM),
                ("lpfnHook", ctypes.c_void_p), ("lpTemplateName", wintypes.LPCWSTR),
                ("pvReserved", ctypes.c_void_p), ("dwReserved", wintypes.DWORD),
                ("FlagsEx", wintypes.DWORD)]


def _user32():
    user32 = ctypes.WinDLL("user32")
    user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowExW.restype = wintypes.HWND
    for name in ("IsWindowVisible", "SetForegroundWindow", "BringWindowToTop"):
        getattr(user32, name).argtypes = [wintypes.HWND]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.EnumThreadWindows.argtypes = [wintypes.DWORD, ctypes.c_void_p, wintypes.LPARAM]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    return user32


def _visible_app_window(user32, title):
    """제목이 같은 Edge 앱 창 중 보이는 것(미니 아이콘이 숨긴 창이나 다른 같은 이름 창은 건너뛴다)."""
    hwnd = None
    while hwnd := user32.FindWindowExW(None, hwnd, "Chrome_WidgetWin_1", title):
        if user32.IsWindowVisible(hwnd):
            return hwnd
    return None


def _bring_forward(user32, thread_id, stop):
    """열기 창이 뜨면 앞으로. 서버 프로세스는 앞 창이 아니라 그냥 띄우면 뒤에 숨는다."""
    found = []
    visit = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(
        lambda hwnd, _: _collect(user32, hwnd, found))
    for _ in range(50):  # 5초
        if stop.is_set():
            return
        user32.EnumThreadWindows(thread_id, visit, 0)
        if found:
            break
        time.sleep(0.1)
    else:
        return
    dialog = found[0]
    front = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
    mine = ctypes.WinDLL("kernel32").GetCurrentThreadId()
    joined = front and front != mine and user32.AttachThreadInput(mine, front, True)
    try:
        user32.BringWindowToTop(dialog)
        user32.SetForegroundWindow(dialog)
    finally:
        if joined:
            user32.AttachThreadInput(mine, front, False)


def _collect(user32, hwnd, found):
    name = ctypes.create_unicode_buffer(32)
    user32.GetClassNameW(hwnd, name, 32)
    if name.value == "#32770" and user32.IsWindowVisible(hwnd):
        found.append(hwnd)
        return False
    return True


def choose_path(owner_title: str, title: str = "아이콘 그림 고르기") -> str | None:
    """고른 파일 경로. 닫으면 None."""
    comdlg32 = ctypes.WinDLL("comdlg32")
    comdlg32.GetOpenFileNameW.argtypes = [ctypes.POINTER(_OPENFILENAMEW)]
    comdlg32.GetOpenFileNameW.restype = wintypes.BOOL
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    ole32.CoInitializeEx.restype = ctypes.c_long

    user32 = _user32()
    owner = _visible_app_window(user32, owner_title)
    buffer = ctypes.create_unicode_buffer(_PATH_LEN)
    dialog = _OPENFILENAMEW(
        lStructSize=ctypes.sizeof(_OPENFILENAMEW), hwndOwner=owner, lpstrFilter=_FILTER,
        nFilterIndex=1, lpstrFile=ctypes.cast(buffer, wintypes.LPWSTR), nMaxFile=_PATH_LEN,
        lpstrTitle=title,
        Flags=_OFN_FILEMUSTEXIST | _OFN_PATHMUSTEXIST | _OFN_NOCHANGEDIR | _OFN_EXPLORER
        | _OFN_HIDEREADONLY)
    started = ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED) >= 0  # 서버 스레드에서 부른다
    stop = threading.Event()
    thread_id = ctypes.WinDLL("kernel32").GetCurrentThreadId()
    threading.Thread(target=_bring_forward, args=(user32, thread_id, stop), daemon=True).start()
    try:
        return buffer.value if comdlg32.GetOpenFileNameW(ctypes.byref(dialog)) else None
    finally:
        stop.set()
        if started:
            ole32.CoUninitialize()


def pick_image(owner_title: str, limit: int) -> bytes | None:
    """고른 파일 내용(limit+1 바이트까지만 읽어 크기 초과를 알 수 있게). 닫거나 못 읽으면 None."""
    path = choose_path(owner_title)
    if not path:
        return None
    try:
        with open(path, "rb") as file:
            return file.read(limit + 1)
    except OSError:
        return None
