"""3단계 테스트 도구. 가짜 과목, 과제, 파일 이름만 쓴다.

테스트가 정하는 약속 (구현은 여기에 맞춘다):
- models.Window(app, exe_path, title), Sample.windows: 보이는 창 전체 (맨 앞 창 포함)
- Recorder(..., recent=() -> [(경로, 수정 시각)], notify=(todo_key, 문구) -> None)
- 항목은 (종류, 값): ("file", 파일 이름), ("program", 소문자 exe), ("url", 주소)
"""
from pathlib import Path

from conftest import T0, run_ticks


def win(app, title, exe_path=None):
    from deskmate.models import Window

    return Window(app, exe_path or rf"C:\FakeApps\{app}", title)


def show(probe, front, *back):
    """front 를 맨 앞에 두고 back 은 뒤에 열어 둔다."""
    probe.app, probe.title = front.app, front.title
    probe.windows = (front, *back)


def front(probe, app, title):
    probe.app, probe.title = app, title


def audio(*apps):
    from deskmate.models import AudioSource

    return tuple(AudioSource(app, None) for app in apps)


def add_todo(store, title="가짜 보고서 작성", course="가짜과목A"):
    from deskmate import todos

    return todos.add(store, title, course=course)


def start(store, key, clock):
    from deskmate import session

    session.start(store, key, clock.now())


def started(store):
    from deskmate import session

    return session.current(store)


def activity(store):
    return store.activity_between(T0.replace(hour=0), T0.replace(hour=23))


def tick(recorder, clock, count=1):
    """count 틱 돌리고 마지막 틱의 (분류, 할 일 key)."""
    run_ticks(recorder, clock, count)
    last = activity(recorder.store)[-1]
    return last.category, last.todo_key


def fake_files(folder, *names):
    """임시 폴더에 빈 파일을 만들고 {이름: 경로}."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name in names:
        (folder / name).write_bytes(b"")
        paths[name] = str(folder / name)
    return paths


class Opener:
    """실제로 열지 않고 요청받은 대상만 남긴다."""

    def __init__(self, failing=()):
        self.opened = []
        self.failing = set(failing)
        self.programs = {}  # 주소를 어느 브라우저로 열라고 했는지

    def __call__(self, target, program=None):
        self.opened.append(target)
        self.programs[target] = program
        if target in self.failing:
            raise OSError("가짜 실패")


class Desk:
    """가짜 책상: 문서 2개, 음악, 최근 파일 목록."""

    def __init__(self, folder):
        self.paths = fake_files(folder, "report.docx", "notes.pdf", "other.docx",
                                "winword.exe", "spotify.exe", "acrord32.exe")
        self.recent = [(self.paths[n], T0) for n in ("report.docx", "notes.pdf", "other.docx")]
        self.report = self.window("winword.exe", "report.docx - Word")
        self.notes = self.window("acrord32.exe", "notes.pdf - Reader")
        self.other = self.window("winword.exe", "other.docx - Word")
        self.music = self.window("spotify.exe", "Spotify")
        self.blank = win("explorer.exe", "바탕 화면")

    def window(self, app, title):
        return win(app, title, self.paths[app])

    def recorder(self, cfg, store, probe, clock, **extra):
        from deskmate.recorder import Recorder

        return Recorder(cfg, store, probe, clock, recent=lambda: self.recent, **extra)
