"""화면을 주소창 없는 Edge 앱 창으로 연다 (요구사항 39)."""
import json
import os
import subprocess
import threading
import time

SIZE = "360,600"
WIDTH, HEIGHT = 360, 600
LIMITS = (240, 1600, 300, 1600)  # 너비 최소와 최대, 높이 최소와 최대 (논리 픽셀)
FILE = "window.json"


def _valid(rect) -> bool:
    if not (isinstance(rect, (list, tuple)) and len(rect) == 4
            and all(isinstance(n, int) and not isinstance(n, bool) for n in rect)):
        return False
    x, y, w, h = rect
    return (LIMITS[0] <= w <= LIMITS[1] and LIMITS[2] <= h <= LIMITS[3]
            and -10000 <= x <= 10000 and -10000 <= y <= 10000)


def load_rect(folder):
    """저장해 둔 (x, y, 너비, 높이). 없거나 이상하면 None."""
    try:
        rect = json.loads((folder / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return tuple(rect) if _valid(rect) else None


def save_rect(folder, rect):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / FILE).write_text(json.dumps(list(rect)), encoding="utf-8")


class Tracker:
    """창 크기와 위치를 읽어 같은 값이 두 번 이어지면 저장한다."""

    def __init__(self, folder, read):
        self.folder, self.read = folder, read
        self._seen, self._saved = None, load_rect(folder)

    def step(self):
        rect = self.read()
        if rect is not None and not _valid(rect):
            rect = None  # 최소화, 화면 밖, 이상한 크기
        if rect is not None and rect == self._seen and rect != self._saved:
            save_rect(self.folder, rect)
            self._saved = rect
        self._seen = rect

    def run(self, every=3.0):
        def loop():
            while True:
                try:
                    self.step()
                except OSError:
                    pass
                time.sleep(every)

        threading.Thread(target=loop, daemon=True).start()


def edge_path() -> str | None:
    for root in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        folder = os.environ.get(root)
        if folder:
            path = os.path.join(folder, "Microsoft", "Edge", "Application", "msedge.exe")
            if os.path.isfile(path):
                return path
    return None


def show(url, title, *, focus, run=subprocess.Popen, fallback, edge=edge_path,
         resize=lambda title: None, profile=None, rect=None):
    """열려 있으면 앞으로 가져오고, 아니면 연다. Edge 가 없으면 기본 브라우저.

    profile 이 있으면 전용 사용자 데이터 폴더로 열어, 켜져 있는 Edge 가 크기를 무시하지 못하게 한다.
    """
    if focus(title):
        return
    path = edge()
    if path and profile is not None:
        x, y, w, h = rect or (None, None, WIDTH, HEIGHT)
        argv = [path, f"--app={url}", f"--window-size={w},{h}"]
        if x is not None:
            argv.append(f"--window-position={x},{y}")
        run(argv + [f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check"])
    elif path:
        run([path, f"--app={url}", f"--window-size={SIZE}"])
        resize(title)
    else:
        fallback(url)
