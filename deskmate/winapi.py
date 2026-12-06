"""윈도우 API 호출(ctypes). parse_hotkey 는 순수 함수이고, DLL 은 부를 때 읽는다."""
import ctypes
import threading
import time
from ctypes import wintypes
from pathlib import Path

from . import tray
from .windows import is_own_window
from .models import Sample, Window

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
_MODIFIERS = {"alt": MOD_ALT, "ctrl": MOD_CONTROL, "shift": MOD_SHIFT, "win": MOD_WIN}
_WM_QUIT, _WM_HOTKEY = 0x0012, 0x0312
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_DESKTOP_SWITCHDESKTOP = 0x0100
_ERROR_ALREADY_EXISTS = 183
_GWL_EXSTYLE, _WS_EX_TOOLWINDOW, _DWMWA_CLOAKED = -20, 0x80, 14
_SHELL_CLASSES = ("Progman", "WorkerW", "Shell_TrayWnd")
_ICON_DIR = Path(__file__).resolve().parents[1] / "assets" / "icons"
_ICON_TIMER, _ICON_MS = 2, 2000
_NIM_MODIFY, _IMAGE_ICON, _LR_LOADFROMFILE, _SM_CXSMICON = 1, 1, 0x10, 49


def parse_hotkey(text: str) -> tuple[int, int]:
    """"ctrl+alt+shift+p" -> (modifier 비트, 가상키)."""
    *modifiers, key = [part.strip().lower() for part in text.split("+")]
    bits = 0
    for name in modifiers:
        if name not in _MODIFIERS:
            raise ValueError(f"알 수 없는 조합키: {text!r}")
        bits |= _MODIFIERS[name]
    if len(key) == 1 and key.isascii() and key.isalnum():
        vk = ord(key.upper())
    elif key[:1] == "f" and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        vk = 0x6F + int(key[1:])
    else:
        raise ValueError(f"알 수 없는 키: {text!r}")
    if not bits:
        raise ValueError(f"조합키가 필요함: {text!r}")
    return bits | MOD_NOREPEAT, vk


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


_dlls = None


def _load():
    """(user32, kernel32). 핸들이 잘리지 않게 형식을 선언한다."""
    global _dlls
    if _dlls is not None:
        return _dlls
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    signatures = {
        user32: {
            "GetForegroundWindow": ([], wintypes.HWND),
            "GetWindowThreadProcessId": ([wintypes.HWND, ctypes.POINTER(wintypes.DWORD)],
                                         wintypes.DWORD),
            "GetWindowTextW": ([wintypes.HWND, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
            "GetWindowTextLengthW": ([wintypes.HWND], ctypes.c_int),
            "IsWindowVisible": ([wintypes.HWND], wintypes.BOOL),
            "GetClassNameW": ([wintypes.HWND, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
            "GetWindowLongW": ([wintypes.HWND, ctypes.c_int], wintypes.LONG),
            "GetShellWindow": ([], wintypes.HWND),
            "EnumWindows": ([enum_proc, wintypes.LPARAM], wintypes.BOOL),
            "GetLastInputInfo": ([ctypes.POINTER(_LASTINPUTINFO)], wintypes.BOOL),
            "OpenInputDesktop": ([wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
            "CloseDesktop": ([wintypes.HANDLE], wintypes.BOOL),
            "RegisterHotKey": ([wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT],
                               wintypes.BOOL),
            "UnregisterHotKey": ([wintypes.HWND, ctypes.c_int], wintypes.BOOL),
            "GetMessageW": ([ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT,
                             wintypes.UINT], ctypes.c_int),
            "PeekMessageW": ([ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT,
                              wintypes.UINT, wintypes.UINT], wintypes.BOOL),
            "PostThreadMessageW": ([wintypes.DWORD, wintypes.UINT, wintypes.WPARAM,
                                    wintypes.LPARAM], wintypes.BOOL),
        },
        kernel32: {
            "OpenProcess": ([wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
            "CloseHandle": ([wintypes.HANDLE], wintypes.BOOL),
            "QueryFullProcessImageNameW": ([wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                            ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
            "GetTickCount": ([], wintypes.DWORD),
            "GetCurrentThreadId": ([], wintypes.DWORD),
            "CreateMutexW": ([ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR], wintypes.HANDLE),
        },
    }
    for dll, functions in signatures.items():
        for name, (argtypes, restype) in functions.items():
            function = getattr(dll, name)
            function.argtypes, function.restype = argtypes, restype
    user32.enum_proc = enum_proc
    _dlls = user32, kernel32
    return _dlls


def _pid_of(hwnd) -> int:
    user32, _ = _load()
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _exe_of(pid: int) -> str:
    """소문자 exe 이름. 권한이 없어 못 읽으면 unknown.exe."""
    path = _path_of(pid)
    return path.rsplit("\\", 1)[-1].lower() if path else "unknown.exe"


def _path_of(pid: int) -> str:
    """실행 파일 전체 경로. 못 읽으면 빈 문자열."""
    _, kernel32 = _load()
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buffer))
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return ""
        return buffer.value
    finally:
        kernel32.CloseHandle(handle)


def _title_of(hwnd) -> str:
    user32, _ = _load()
    buffer = ctypes.create_unicode_buffer(user32.GetWindowTextLengthW(hwnd) + 1)
    user32.GetWindowTextW(hwnd, buffer, len(buffer))
    return buffer.value


def foreground_window() -> tuple[str, str]:
    user32, _ = _load()
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "", ""
    return _exe_of(_pid_of(hwnd)), _title_of(hwnd)


def window_titles() -> tuple[dict[int, str], dict[str, str]]:
    """보이는 최상위 창 제목을 pid별, exe별로. 앞에 있는 창이 우선."""
    user32, _ = _load()
    by_pid, by_exe = {}, {}

    def visit(hwnd, _param):
        if user32.IsWindowVisible(hwnd):
            title = _title_of(hwnd)
            if title:
                pid = _pid_of(hwnd)
                by_pid.setdefault(pid, title)
                by_exe.setdefault(_exe_of(pid), title)
        return True

    user32.EnumWindows(user32.enum_proc(visit), 0)
    by_exe.pop("unknown.exe", None)
    return by_pid, by_exe


def _is_cloaked(hwnd) -> bool:
    cloaked = wintypes.DWORD()
    ctypes.WinDLL("dwmapi").DwmGetWindowAttribute(
        wintypes.HWND(hwnd), _DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return bool(cloaked.value)


def _find_window(title: str):
    """제목이 같은 Edge 앱 창의 (user32, 핸들 | None). 숨은 창도 찾는다. 같은 이름의 폴더 창은 종류가 다르다."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.FindWindowW.argtypes, user32.FindWindowW.restype = [wintypes.LPCWSTR] * 2, wintypes.HWND
    for name in ("IsIconic", "IsWindowVisible", "SetForegroundWindow", "GetDpiForWindow"):
        getattr(user32, name).argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    hwnd = user32.FindWindowW("Chrome_WidgetWin_1", title)
    return user32, hwnd or None


def _app_window(title: str):
    """_find_window 중 보이는 것만."""
    user32, hwnd = _find_window(title)
    return user32, hwnd if hwnd and user32.IsWindowVisible(hwnd) else None


def window_state(title: str) -> str:
    """none | normal | minimized | hidden (미니 아이콘이 숨겨 둔 창)."""
    user32, hwnd = _find_window(title)
    if not hwnd:
        return "none"
    if not user32.IsWindowVisible(hwnd):
        return "hidden"
    return "minimized" if user32.IsIconic(hwnd) else "normal"


def hide_window(title: str):
    user32, hwnd = _find_window(title)
    if hwnd:
        user32.ShowWindow(hwnd, 0)  # SW_HIDE: 작업표시줄에서도 사라진다


def show_window(title: str) -> bool:
    """숨긴 창이나 최소화한 창을 되살려 앞으로. 없으면 False."""
    user32, hwnd = _find_window(title)
    if not hwnd:
        return False
    user32.ShowWindow(hwnd, 5)  # SW_SHOW
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.SetForegroundWindow(hwnd)
    return True


def focus_window(title: str) -> bool:
    """제목이 같은 앱 창을 앞으로(숨은 창 포함). 없으면 False. (브라우저 탭은 제목 뒤가 더 붙는다.)"""
    return show_window(title)


def resize_window(title: str, width=360, height=600, wait_sec=5.0):
    """새로 연 앱 창이 뜨면 크기를 맞춘다. Edge 가 이미 켜져 있으면 --window-size 를 무시한다."""
    end = time.monotonic() + wait_sec
    while time.monotonic() < end:
        user32, hwnd = _app_window(title)
        if hwnd:
            break
        time.sleep(0.1)
    else:
        return
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [
        wintypes.UINT]
    user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    previous = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # 실제 픽셀로 다룬다
    try:
        scale = user32.GetDpiForWindow(hwnd) / 96
        time.sleep(0.3)  # 창이 뜬 직후에는 Edge 가 저장해 둔 크기로 다시 바꾼다
        user32.SetWindowPos(hwnd, None, 0, 0, round(width * scale), round(height * scale),
                            0x0002 | 0x0004)  # 위치와 순서는 그대로
    finally:
        user32.SetThreadDpiAwarenessContext(previous)


def window_rect(title: str):
    """앱 창의 (x, y, 너비, 높이)를 논리 픽셀로. 없거나 최소화면 None."""
    user32, hwnd = _app_window(title)
    if not hwnd or user32.IsIconic(hwnd):
        return None
    user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    previous = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    try:
        rect = wintypes.RECT()
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        scale = user32.GetDpiForWindow(hwnd) / 96
    finally:
        user32.SetThreadDpiAwarenessContext(previous)
    return tuple(round(n / scale) for n in (rect.left, rect.top, rect.right - rect.left,
                                            rect.bottom - rect.top))


def list_windows(skip_title: str = "") -> tuple[Window, ...]:
    """보이는 최상위 창. 도구 창, 숨은(cloaked) 창, 셸은 뺀다. skip_title 이 있으면 DeskMate 화면도."""
    user32, _ = _load()
    shell = user32.GetShellWindow()
    windows = []

    def visit(hwnd, _param):
        if not user32.IsWindowVisible(hwnd) or hwnd == shell:
            return True
        title = _title_of(hwnd)
        if not title:
            return True
        if user32.GetWindowLongW(hwnd, _GWL_EXSTYLE) & _WS_EX_TOOLWINDOW or _is_cloaked(hwnd):
            return True
        name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, name, len(name))
        if name.value in _SHELL_CLASSES:
            return True
        path = _path_of(_pid_of(hwnd))
        if path:
            app = path.rsplit("\\", 1)[-1].lower()
            if not (skip_title and is_own_window(app, title)):
                windows.append(Window(app, path, title))
        return True

    user32.EnumWindows(user32.enum_proc(visit), 0)
    return tuple(windows)


def idle_seconds() -> float:
    user32, kernel32 = _load()
    info = _LASTINPUTINFO(cbSize=ctypes.sizeof(_LASTINPUTINFO))
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    # 32비트 틱은 약 49.7일마다 0으로 돌아간다.
    return ((kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000


def is_locked() -> bool:
    user32, _ = _load()
    desktop = user32.OpenInputDesktop(0, False, _DESKTOP_SWITCHDESKTOP)
    if not desktop:
        return True
    user32.CloseDesktop(desktop)
    return foreground_window()[0] == "lockapp.exe"


class WindowsProbe:
    def __init__(self, audio_probe, clock, skip_title="", media_reader=None):
        self.media_reader = media_reader
        self.skip_title = skip_title
        self.audio_probe = audio_probe
        self.clock = clock

    def sample(self) -> Sample:
        ts = self.clock.now()
        app, title = foreground_window()
        reader = self.media_reader
        media = reader.sessions() if reader else ()
        return Sample(ts=ts, app=app, title=title, idle_seconds=idle_seconds(),
                      locked=is_locked(), audio=self.audio_probe.sources(),
                      windows=list_windows(self.skip_title),
                      media=media, media_error=reader.error if reader else "")


class HotkeyListener:
    """전용 스레드에서 전역 단축키를 등록하고 메시지를 받는다."""

    def __init__(self, hotkeys: dict, on_error=lambda error: None):
        self.hotkeys = [(text, parse_hotkey(text), cb) for text, cb in hotkeys.items()]
        self.on_error = on_error
        self._thread = None
        self._thread_id = None
        self._ready = threading.Event()

    def start(self):
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        self._ready.wait(5)

    def stop(self):
        if self._thread is None:
            return
        user32, _ = _load()
        user32.PostThreadMessageW(self._thread_id, _WM_QUIT, 0, 0)
        self._thread.join(5)
        self._thread = None

    def _loop(self):
        user32, kernel32 = _load()
        self._thread_id = kernel32.GetCurrentThreadId()
        message = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # 메시지 큐 만들기
        registered = {}
        for number, (text, (modifiers, vk), callback) in enumerate(self.hotkeys, 1):
            if user32.RegisterHotKey(None, number, modifiers, vk):
                registered[number] = callback
            else:
                self.on_error(OSError(f"단축키 등록 실패(다른 프로그램이 사용 중): {text}"))
        self._ready.set()
        try:
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == _WM_HOTKEY and message.wParam in registered:
                    try:
                        registered[message.wParam]()
                    except Exception as e:
                        self.on_error(e)
        finally:
            for number in registered:
                user32.UnregisterHotKey(None, number)


_mutexes = []


def acquire_single_instance(name: str) -> bool:
    """프로세스가 끝날 때까지 뮤텍스를 쥔다. 이미 있으면 False."""
    _, kernel32 = _load()
    handle = kernel32.CreateMutexW(None, False, name)
    error = ctypes.get_last_error()
    if not handle:
        return False
    if error == _ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return False
    _mutexes.append(handle)
    return True


_WM_DESTROY, _WM_CLOSE, _WM_NULL, _WM_TIMER = 0x0002, 0x0010, 0x0000, 0x0113
_WM_LBUTTONUP, _WM_RBUTTONUP, _WM_TRAY = 0x0202, 0x0205, 0x8001
_NIM_ADD, _NIM_DELETE = 0, 2
_NIF_MESSAGE, _NIF_ICON, _NIF_TIP = 1, 2, 4
_MF_GRAYED, _TPM_RIGHTBUTTON, _TPM_RETURNCMD = 0x1, 0x2, 0x100
_IDI_APPLICATION = 32512  # 윈도우 기본 아이콘. 그림은 화면 단계에서 정한다.
_RETRY_MS = 5000


class _NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT),
                ("uFlags", wintypes.UINT), ("uCallbackMessage", wintypes.UINT),
                ("hIcon", wintypes.HANDLE), ("szTip", wintypes.WCHAR * 128),
                ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD),
                ("szInfo", wintypes.WCHAR * 256), ("uVersion", wintypes.UINT),
                ("szInfoTitle", wintypes.WCHAR * 64), ("dwInfoFlags", wintypes.DWORD),
                ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wintypes.HANDLE)]


class TrayIcon:
    """전용 스레드의 숨은 창으로 트레이 아이콘을 띄운다. controls 는 tray.Controls."""

    def __init__(self, controls, on_error=lambda error: None, tooltip="DeskMate"):
        self.controls = controls
        self.on_error = on_error
        self.tooltip = tooltip
        self.added = False
        self._icons = {}
        self._hwnd = None
        self._thread = None
        self._ready = threading.Event()

    def start(self):
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        self._ready.wait(5)

    def stop(self):
        if self._thread is None:
            return
        if self._hwnd:
            self._user32.PostMessageW(self._hwnd, _WM_CLOSE, 0, 0)
        self._thread.join(5)
        self._thread = None

    def _loop(self):
        try:
            self._create()
            self._ready.set()
            message = wintypes.MSG()
            while self._user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                self._user32.TranslateMessage(ctypes.byref(message))
                self._user32.DispatchMessageW(ctypes.byref(message))
        except Exception as e:  # 아이콘이 없어도 기록은 계속한다
            self.on_error(e)
        finally:
            self._ready.set()

    def _create(self):
        # 다른 곳의 형식 선언과 섞이지 않게 따로 읽는다.
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        lresult = wintypes.LPARAM
        wndproc = ctypes.WINFUNCTYPE(lresult, wintypes.HWND, wintypes.UINT,
                                     wintypes.WPARAM, wintypes.LPARAM)

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", wndproc),
                        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                        ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HANDLE),
                        ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HANDLE),
                        ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

        hwnd, uint, handle = wintypes.HWND, wintypes.UINT, wintypes.HANDLE
        wparam, lparam, text = wintypes.WPARAM, wintypes.LPARAM, wintypes.LPCWSTR
        msg = ctypes.POINTER(wintypes.MSG)
        signatures = {
            "RegisterClassW": ([ctypes.POINTER(WNDCLASSW)], wintypes.ATOM),
            "UnregisterClassW": ([text, wintypes.HINSTANCE], wintypes.BOOL),
            "CreateWindowExW": ([wintypes.DWORD, text, text, wintypes.DWORD] + [ctypes.c_int] * 4
                                + [hwnd, handle, wintypes.HINSTANCE, ctypes.c_void_p], hwnd),
            "DestroyWindow": ([hwnd], wintypes.BOOL),
            "DefWindowProcW": ([hwnd, uint, wparam, lparam], lresult),
            "GetMessageW": ([msg, hwnd, uint, uint], ctypes.c_int),
            "TranslateMessage": ([msg], wintypes.BOOL),
            "DispatchMessageW": ([msg], lresult),
            "PostMessageW": ([hwnd, uint, wparam, lparam], wintypes.BOOL),
            "PostQuitMessage": ([ctypes.c_int], None),
            "RegisterWindowMessageW": ([text], uint),
            "SetTimer": ([hwnd, wparam, uint, ctypes.c_void_p], wparam),
            "KillTimer": ([hwnd, wparam], wintypes.BOOL),
            "LoadIconW": ([wintypes.HINSTANCE, ctypes.c_void_p], handle),
            "LoadImageW": ([wintypes.HINSTANCE, text, uint, ctypes.c_int, ctypes.c_int, uint],
                           handle),
            "GetSystemMetrics": ([ctypes.c_int], ctypes.c_int),
            "CreatePopupMenu": ([], handle),
            "AppendMenuW": ([handle, uint, wparam, text], wintypes.BOOL),
            "TrackPopupMenu": ([handle, uint, ctypes.c_int, ctypes.c_int, ctypes.c_int, hwnd,
                                ctypes.c_void_p], ctypes.c_int),
            "DestroyMenu": ([handle], wintypes.BOOL),
            "GetCursorPos": ([ctypes.POINTER(wintypes.POINT)], wintypes.BOOL),
            "SetForegroundWindow": ([hwnd], wintypes.BOOL),
        }
        for name, (argtypes, restype) in signatures.items():
            function = getattr(user32, name)
            function.argtypes, function.restype = argtypes, restype
        shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(_NOTIFYICONDATAW)]
        shell32.Shell_NotifyIconW.restype = wintypes.BOOL
        kernel32.GetModuleHandleW.argtypes = [text]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE
        self._user32, self._shell32 = user32, shell32

        # 탐색기가 다시 시작되면 아이콘을 다시 등록해야 한다.
        self._taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
        instance = kernel32.GetModuleHandleW(None)
        self._wndproc = wndproc(self._on_message)  # 창이 사는 동안 참조를 유지한다
        name = f"DeskMateTray{id(self)}"
        window_class = WNDCLASSW(lpfnWndProc=self._wndproc, hInstance=instance,
                                 lpszClassName=name)
        if not user32.RegisterClassW(ctypes.byref(window_class)):
            raise ctypes.WinError(ctypes.get_last_error())
        self._class = name, instance
        # 보이지 않는 최상위 창. 메시지 전용 창은 TaskbarCreated 를 받지 못한다.
        self._hwnd = user32.CreateWindowExW(0, name, None, 0, 0, 0, 0, 0,
                                            None, None, instance, None)
        if not self._hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        self._data = _NOTIFYICONDATAW(
            cbSize=ctypes.sizeof(_NOTIFYICONDATAW), hWnd=self._hwnd, uID=1,
            uFlags=_NIF_MESSAGE | _NIF_ICON | _NIF_TIP, uCallbackMessage=_WM_TRAY,
            hIcon=self._load_icon(), szTip=self.tooltip)
        self._add()
        user32.SetTimer(self._hwnd, _ICON_TIMER, _ICON_MS, None)

    def _load_icon(self):
        """상태에 맞는 아이콘. 파일을 못 읽으면 윈도우 기본 아이콘."""
        custom = getattr(self.controls, "icon_file", lambda: None)()
        path = custom or _ICON_DIR / f"{self.controls.icon()}.ico"
        # 사진을 바꾸면 같은 경로라도 새로 읽는다.
        name = str(path), custom.stat().st_mtime_ns if custom else 0
        if name not in self._icons:
            size = self._user32.GetSystemMetrics(_SM_CXSMICON)
            self._icons[name] = self._user32.LoadImageW(
                None, str(path), _IMAGE_ICON, size, size, _LR_LOADFROMFILE)
        return self._icons[name] or self._user32.LoadIconW(None, _IDI_APPLICATION)

    def _refresh_icon(self):
        """단축키나 CLI 로 상태가 바뀌어도 따라간다."""
        icon = self._load_icon()
        if icon != self._data.hIcon:
            self._data.hIcon = icon
            if self.added:
                self._shell32.Shell_NotifyIconW(_NIM_MODIFY, ctypes.byref(self._data))

    def _add(self):
        self.added = bool(self._shell32.Shell_NotifyIconW(_NIM_ADD, ctypes.byref(self._data)))
        if self.added:
            self._user32.KillTimer(self._hwnd, 1)
        else:  # 로그온 직후처럼 작업 표시줄이 아직 없으면 다시 시도한다
            self._user32.SetTimer(self._hwnd, 1, _RETRY_MS, None)

    def _on_message(self, hwnd, message, wparam, lparam):
        try:
            if message == _WM_TRAY:
                if lparam == _WM_LBUTTONUP:
                    self.controls.run(tray.OPEN)
                elif lparam == _WM_RBUTTONUP:
                    self._show_menu()
                return 0
            if message == _WM_TIMER and wparam == _ICON_TIMER:
                self._refresh_icon()
                return 0
            if message == self._taskbar_created or (message == _WM_TIMER and not self.added):
                self._add()
                return 0
            if message == _WM_DESTROY:
                self._shell32.Shell_NotifyIconW(_NIM_DELETE, ctypes.byref(self._data))
                self.added = False
                self._user32.PostQuitMessage(0)
                return 0
        except Exception as e:  # 콜백 밖으로 예외를 내보내지 않는다
            self.on_error(e)
        return self._user32.DefWindowProcW(hwnd, message, wparam, lparam)

    def _show_menu(self):
        user32 = self._user32
        menu = user32.CreatePopupMenu()
        try:
            for command, label, enabled in self.controls.menu():
                user32.AppendMenuW(menu, 0 if enabled else _MF_GRAYED, command, label)
            point = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(point))
            user32.SetForegroundWindow(self._hwnd)  # 바깥을 누르면 메뉴가 닫히게
            command = user32.TrackPopupMenu(menu, _TPM_RETURNCMD | _TPM_RIGHTBUTTON,
                                            point.x, point.y, 0, self._hwnd, None)
            user32.PostMessageW(self._hwnd, _WM_NULL, 0, 0)
        finally:
            user32.DestroyMenu(menu)
        if command:
            self.controls.run(command)
