"""기록기가 오류로 꺼지면 다시 시작한다."""
import subprocess
import time

STABLE_SEC = 60


def _spawn(cmd):
    return subprocess.Popen(cmd, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def run_supervised(cmd, spawn=_spawn, sleep=time.sleep, max_backoff=60):
    """spawn(cmd) 는 wait() 가 종료 코드를 돌려주는 객체를 준다. 코드 0이면 끝."""
    delay = 1
    while True:
        started = time.monotonic()
        try:
            code = spawn(cmd).wait()
        except OSError:
            code = 1
        if code == 0:
            return
        if time.monotonic() - started > STABLE_SEC:
            delay = 1
        sleep(delay)
        delay = min(delay * 2, max_backoff)
