"""요구사항 9 — 오류로 꺼지면 다시 시작."""


class FakeChild:
    def __init__(self, code):
        self.returncode = code

    def wait(self, timeout=None):
        return self.returncode


def _run(codes):
    from deskmate.supervisor import run_supervised

    remaining, spawned, sleeps = list(codes), [], []

    def spawn(cmd):
        spawned.append(cmd)
        return FakeChild(remaining.pop(0))

    run_supervised(["fake"], spawn=spawn, sleep=sleeps.append)
    return spawned, sleeps


def test_restarts_after_crash_until_clean_exit():
    spawned, sleeps = _run([1, 1, 0])
    assert len(spawned) == 3
    assert sleeps == [1, 2]


def test_clean_exit_is_not_restarted():
    spawned, sleeps = _run([0])
    assert len(spawned) == 1
    assert sleeps == []
