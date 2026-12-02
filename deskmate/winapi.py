"""윈도우 API 호출(ctypes). parse_hotkey 는 순수 함수이고, DLL 은 부를 때 읽는다."""
import ctypes
import threading
from ctypes import wintypes

from .models import Sample, Window

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
_MODIFIERS = {"alt": MOD_ALT, "ctrl": MOD_CONTROL, "shift": MOD_SHIFT, "win": MOD_WIN}
_WM_QUIT, _WM_HOTKEY = 0x0012, 0x0312
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_DESKTOP_SWITCHDESKTOP = 0x0100
_ERROR_ALREADY_EXISTS = 183
_GWL_EXSTYLE, _WS_EX_TOOLWINDOW, _DWMWA_CLOAKED = -20, 0x80, 14
_SHELL_CLASSES = ("Progman", "WorkerW", "Shell_TrayWnd")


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


def list_windows(skip_title: str = "") -> tuple[Window, ...]:
    """보이는 최상위 창. 도구 창, 숨은(cloaked) 창, 셸, skip_title 로 시작하는 창은 뺀다."""
    user32, _ = _load()
    shell = user32.GetShellWindow()
    windows = []

    def visit(hwnd, _param):
        if not user32.IsWindowVisible(hwnd) or hwnd == shell:
            return True
        title = _title_of(hwnd)
        if not title or (skip_title and title.startswith(skip_title)):
            return True
        if user32.GetWindowLongW(hwnd, _GWL_EXSTYLE) & _WS_EX_TOOLWINDOW or _is_cloaked(hwnd):
            return True
        name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, name, len(name))
        if name.value in _SHELL_CLASSES:
            return True
        path = _path_of(_pid_of(hwnd))
        if path:
            windows.append(Window(path.rsplit("\\", 1)[-1].lower(), path, title))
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
