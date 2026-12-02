"""요구사항 20 — 파일 이름을 "최근 파일" 경로와 잇는다 (20-B).

recent_files.match(name, [(경로, 수정 시각)]) -> 경로 | None
"""
from datetime import timedelta

import pytest

from conftest import T0

ENTRIES = [(r"C:\old\report.docx", T0),
           (r"C:\new\Report.docx", T0 + timedelta(days=1)),
           (r"C:\x\notes.pdf", T0)]


@pytest.mark.parametrize("name, path", [
    ("report.docx", r"C:\new\Report.docx"),
    ("notes", r"C:\x\notes.pdf"),
    ("notes.docx", None),
    ("missing.docx", None),
])
def test_match(name, path):
    from deskmate.recent_files import match

    assert match(name, ENTRIES) == path


def test_unknown_path_stays_listed_but_is_not_opened(tmp_path, cfg, store, probe, clock):
    from conftest import run_ticks
    from deskmate import environment, launcher
    from stage3 import Desk, Opener, add_todo, show, start

    desk = Desk(tmp_path / "desk")
    desk.recent = []
    key = add_todo(store)
    start(store, key, clock)
    show(probe, desk.report)
    run_ticks(desk.recorder(cfg, store, probe, clock), clock, 3)

    assert ("file", "report.docx") in environment.build(store, key).items
    opener = Opener()
    launcher.launch(store, cfg, key, clock.now(), (), opener)
    assert opener.opened == []
