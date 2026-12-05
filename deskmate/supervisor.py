"""기록기가 오류로 꺼지면 다시 시작한다."""
import subprocess
import time
from datetime import datetime

STABLE_SEC = 60


def _spawn(cmd):
    return subprocess.Popen(cmd, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def file_log(path):
    """시각과 한 줄을 덧붙인다. 못 써도 감시는 계속한다."""
    def write(line):
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {line}\n")
        except OSError:
            pass

    return write


def run_supervised(cmd, spawn=_spawn, sleep=time.sleep, max_backoff=60, log=lambda line: None):
    """spawn(cmd) 는 wait() 가 종료 코드를 돌려주는 객체를 준다. 코드 0이면 끝."""
    delay = 1
    while True:
        started = time.monotonic()
        log("기록기 시작")
        try:
            code = spawn(cmd).wait()
        except OSError:
            code = 1
        log(f"기록기 종료 코드 {code}")
        if code == 0:
            return
        if time.monotonic() - started > STABLE_SEC:
            delay = 1
        log(f"{delay}초 뒤 재시작")
        sleep(delay)
        delay = min(delay * 2, max_backoff)
