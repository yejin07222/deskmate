"""최소화한 DeskMate 창 대신 바탕화면에 뜨는 작은 아이콘 (PLAN.md ⑥-2).

판단과 읽기는 여기서 하고, 창 그리기(tkinter)는 별도 프로세스(`python -m deskmate.mini`)에서 한다.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

from . import autos, control, images, session, study_off
from .config import CONFIG_PATH, PROJECT_ROOT, load_config
from .store import from_text

TITLE = "DeskMate 미니"
SIZE = 56
KEY = (1, 2, 3)  # 창에서 투명하게 빼는 색
POLL_MS = 500
DRAG_PX = 3
_FILE = "mini.json"
_DEFAULTS = PROJECT_ROOT / "assets" / "icons"


def wanted(state) -> tuple[bool, bool]:
    """DeskMate 창의 상태(none|normal|minimized|hidden)에서 (창을 숨길지, 아이콘을 띄울지)."""
    return state == "minimized", state in ("minimized", "hidden")


def state(store) -> str:
    """상태 점: 일시정지가 공부 모드보다 앞선다."""
    if control.is_paused(store):
        return "pause"
    return "study" if control.is_hand_study(store) else "rec"


def timer_text(store, now) -> str:
    if not session.current(store):
        return ""
    seconds = max(0, int((now - from_text(store.get_state("session_since"))).total_seconds()))
    return f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


BADGE_COLOR = "#9a4f47"  # 마감 표시의 탁한 빨강
LINE_MAX = 24
NORMAL_LINE_SEC = 10


def _pending(store, now) -> list[dict]:
    from . import coach

    return coach.open_suggestions(store, now)  # 최근 것부터, 15분 규칙. 읽기만 한다


def badge(store, now) -> int:
    """답을 기다리는 제안과 질문 수."""
    return len(_pending(store, now))


def badge_text(count) -> str:
    return "" if count <= 0 else str(count) if count < 10 else "9+"


def ask_line(store, now) -> str:
    """타이머 자리에 보일 가장 최근 제안 한 줄. 조용히는 없고, 보통은 10초, 빡빡하게는 답할 때까지."""
    from . import coach

    pending = _pending(store, now)
    level = coach.level(store)
    if not pending or level == "quiet":
        return ""
    row = pending[0]
    if level == "normal" and (now - from_text(row["ts"])).total_seconds() >= NORMAL_LINE_SEC:
        return ""
    line = row["message"].splitlines()[0]
    return line if len(line) <= LINE_MAX else line[:LINE_MAX - 1] + "…"


def label_text(store, now) -> str:
    return study_off.line(store, now) or autos.line(store, now) or ask_line(store, now) or timer_text(store, now)


def flatten(image):
    """창에 올릴 그림: 절반 미만으로 투명한 곳은 KEY 로 비우고, 나머지는 색 그대로 불투명하게."""
    from PIL import Image

    rgba = image.convert("RGBA")
    flat = Image.new("RGB", rgba.size, KEY)
    raw = rgba.tobytes()
    flat.putdata([(raw[i], raw[i + 1], raw[i + 2]) if raw[i + 3] >= 128 else KEY
                  for i in range(0, len(raw), 4)])
    return flat


def icon_path(store) -> Path:
    """미니 아이콘으로 고른 그림, 없으면 내가 고른 트레이 아이콘, 없으면 기본 아이콘."""
    name = state(store)
    own = images.mini_path(store.icons_dir, name)
    if own.is_file():
        return own
    custom = images.app_path(store.icons_dir, name)
    return custom if custom.is_file() else _DEFAULTS / f"tray_{'rec' if name == 'rec' else name}_32.png"


def on_top(store) -> bool:
    return store.get_setting("mini_top", "1") != "0"


def load_pos(folder):
    try:
        pos = json.loads((Path(folder) / _FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ok = (isinstance(pos, list) and len(pos) == 2
          and all(isinstance(n, int) and not isinstance(n, bool) and -10000 <= n <= 10000
                  for n in pos) and min(pos) > -5000)
    return tuple(pos) if ok else None


def save_pos(folder, pos):
    Path(folder).mkdir(parents=True, exist_ok=True)
    (Path(folder) / _FILE).write_text(json.dumps(list(pos)), encoding="utf-8")


def start(data_dir=None, run=subprocess.Popen, pid=None, python=None):
    """기록기가 켜질 때 미니 아이콘 프로세스를 띄운다."""
    argv = [python or sys.executable, "-m", "deskmate.mini", "--parent", str(pid or os.getpid())]
    env = {**os.environ, "DESKMATE_DATA": str(data_dir)} if data_dir else None
    kwargs = {"cwd": PROJECT_ROOT, "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    if env:
        kwargs["env"] = env
    return run(argv, **kwargs)


def _parent_alive(pid) -> bool:
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    code = ctypes.c_ulong()
    kernel32.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))
    kernel32.CloseHandle(ctypes.c_void_p(handle))
    return code.value == 259  # STILL_ACTIVE


def _run(parent) -> int:
    import ctypes
    import tkinter

    from PIL import Image, ImageTk

    from . import web, winapi
    from .recorder import SystemClock
    from .store import Store

    if not winapi.acquire_single_instance("Local\\DeskMate-mini"):
        return 0
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)  # 흐릿하지 않게 실제 픽셀로
    except (OSError, AttributeError):
        pass
    data = Path(os.environ.get("DESKMATE_DATA") or PROJECT_ROOT / "data")
    store, clock = Store.open(data), SystemClock()
    try:
        interval = load_config(CONFIG_PATH).interval_sec
    except Exception:
        interval = 5
    root = tkinter.Tk()
    root.title(TITLE)
    root.overrideredirect(True)
    key = "#%02x%02x%02x" % KEY
    root.configure(bg=key)
    root.attributes("-transparentcolor", key)
    size = SIZE  # 화면 배율로 키우지 않는다
    picture = tkinter.Label(root, bg=key, bd=0)
    picture.pack()
    number = tkinter.Label(root, bg=BADGE_COLOR, fg="#fcfdfc", bd=0, padx=4,
                           font=("Malgun Gothic", 8, "bold"))
    timer = tkinter.Label(root, bg="#3a3532", fg="#fcfdfc", bd=0, padx=4,
                          font=("Malgun Gothic", 8))
    pos = load_pos(data) or (root.winfo_screenwidth() - size - 40,
                             root.winfo_screenheight() - size - 120)
    root.geometry(f"+{pos[0]}+{pos[1]}")
    root.withdraw()
    shown, current, photo, drag = False, None, None, {}

    def draw():
        nonlocal current, photo
        path = icon_path(store)
        stamp = (path, path.stat().st_mtime if path.exists() else 0)
        if stamp != current:
            with Image.open(path) as image:
                rgba = image.convert("RGBA")
                if rgba.size != (size, size):
                    rgba = rgba.convert("RGBa").resize((size, size), Image.LANCZOS).convert("RGBA")
                photo = ImageTk.PhotoImage(flatten(rgba))
            picture.configure(image=photo)
            current = stamp
        text = label_text(store, clock.now())
        if text:
            timer.configure(text=text)
            timer.pack()
        else:
            timer.pack_forget()
        count = badge_text(badge(store, clock.now()))
        if count:
            number.configure(text=count)
            number.place(relx=1.0, x=-2, y=2, anchor="ne", in_=picture)
        else:
            number.place_forget()

    def refresh():
        nonlocal shown
        if not _parent_alive(parent):
            root.destroy()
            return
        try:
            hide_main, show_mini = wanted(winapi.window_state(web.PAGE_TITLE))
            if hide_main:
                winapi.hide_window(web.PAGE_TITLE)
            show_mini = show_mini or study_off.fresh(store, clock.now()) or bool(autos.line(store, clock.now()))
            if show_mini:
                draw()
                root.attributes("-topmost", on_top(store))
                if not shown:
                    root.deiconify()
                    shown = True
            elif shown:
                root.withdraw()
                shown = False
        except Exception:  # 한 번 실패해도 다음 확인에서 다시 한다
            pass
        root.after(POLL_MS, refresh)

    def press(event):
        drag.update(x=event.x_root, y=event.y_root, left=root.winfo_x(), top=root.winfo_y(),
                    moved=False)

    def motion(event):
        dx, dy = event.x_root - drag["x"], event.y_root - drag["y"]
        if drag["moved"] or abs(dx) > DRAG_PX or abs(dy) > DRAG_PX:
            drag["moved"] = True
            root.geometry(f"+{drag['left'] + dx}+{drag['top'] + dy}")

    def release(event):
        if drag.get("moved"):
            save_pos(data, (root.winfo_x(), root.winfo_y()))
        elif event.widget is timer and study_off.line(store, clock.now()):  # "[다시 켜기]"
            study_off.restore(store, clock.now())
        elif event.widget is timer and autos.line(store, clock.now()):  # "[취소]"
            autos.cancel(store, clock.now(), interval)
        else:
            winapi.show_window(web.PAGE_TITLE)

    for widget in (root, picture, timer, number):
        widget.bind("<ButtonPress-1>", press)
        widget.bind("<B1-Motion>", motion)
        widget.bind("<ButtonRelease-1>", release)
    root.after(POLL_MS, refresh)
    root.mainloop()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(_run(int(sys.argv[sys.argv.index("--parent") + 1])))
    except Exception:
        sys.exit(1)
