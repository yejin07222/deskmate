"""기록기가 살아서 돌고 있었는지 남기는 박동 (PLAN.md ⑳).

절전이면 프로세스가 멈춰 박동도 끊기고, 틱이 느려서 늦은 것이면 박동은 계속 뛴다.
"""
import threading
from collections import deque
from datetime import timedelta

SLEEP_SILENCE_SEC = 30  # 빈틈 안에서 박동이 이만큼 끊겼으면 절전
BEAT_SEC = 1.0
KEEP = 1800  # 30분어치


class Heartbeat:
    def __init__(self, clock):
        self.clock = clock
        self._beats = deque(maxlen=KEEP)
        self._lock = threading.Lock()

    def pulse(self, ts=None):
        with self._lock:
            self._beats.append(ts or self.clock.now())

    def longest_silence(self, start, end) -> float:
        """start 부터 end 사이에 박동이 가장 길게 끊긴 시간(초). 박동이 없으면 전체."""
        with self._lock:
            inside = sorted(b for b in self._beats if start <= b <= end)
        longest, previous = timedelta(0), start
        for beat in inside + [end]:
            longest = max(longest, beat - previous)
            previous = beat
        return longest.total_seconds()

    def run(self, stop: threading.Event):
        while not stop.is_set():
            self.pulse()
            stop.wait(BEAT_SEC)
