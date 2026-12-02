"""'그 시간에 공부했나요?' 창. tkinter 는 별도 프로세스에서 띄운다."""
import subprocess
import sys

from .config import PROJECT_ROOT
from .models import IdleSpan

YES, NO, CLOSED = 0, 1, 2


def ask_study(span: IdleSpan) -> bool | None:
    """창이 닫힐 때까지 기다린다. 워커 스레드에서 부를 것."""
    code = subprocess.run(
        [sys.executable, "-m", "deskmate.ask_dialog",
         span.start.strftime("%H:%M"), span.end.strftime("%H:%M")],
        cwd=PROJECT_ROOT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
    return {YES: True, NO: False}.get(code)


def _show(start: str, end: str) -> int:
    import tkinter

    result = [CLOSED]
    root = tkinter.Tk()
    root.title("DeskMate")
    root.attributes("-topmost", True)
    tkinter.Label(root, text=f"{start} ~ {end} 동안 입력이 없었어요.\n그 시간에 공부했나요?",
                  padx=30, pady=20).pack()
    buttons = tkinter.Frame(root, pady=10)
    buttons.pack()

    def choose(code):
        result[0] = code
        root.destroy()

    for text, code in (("예", YES), ("아니오", NO)):
        tkinter.Button(buttons, text=text, width=10,
                       command=lambda c=code: choose(c)).pack(side="left", padx=8)
    root.mainloop()
    return result[0]


if __name__ == "__main__":
    try:
        exit_code = _show(*sys.argv[1:3])
    except Exception:
        exit_code = CLOSED  # 창을 못 띄운 것을 "아니오"로 읽으면 안 된다
    sys.exit(exit_code)
