"""화면을 주소창 없는 Edge 앱 창으로 연다 (요구사항 39)."""
import os
import subprocess

SIZE = "360,600"


def edge_path() -> str | None:
    for root in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        folder = os.environ.get(root)
        if folder:
            path = os.path.join(folder, "Microsoft", "Edge", "Application", "msedge.exe")
            if os.path.isfile(path):
                return path
    return None


def show(url, title, *, focus, run=subprocess.Popen, fallback, edge=edge_path,
         resize=lambda title: None):
    """열려 있으면 앞으로 가져오고, 아니면 연다. Edge 가 없으면 기본 브라우저."""
    if focus(title):
        return
    path = edge()
    if path:
        run([path, f"--app={url}", f"--window-size={SIZE}"])
        resize(title)
    else:
        fallback(url)
