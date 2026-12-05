"""주소 모양의 창 제목 (PLAN.md). 가짜 주소만.

약속: privacy.mask_address(제목), titles.preview(store) -> [(표, 바꾸기 전, 바꾼 뒤, 행 수)],
titles.apply(store) -> 바꾼 행 수.
"""
import pytest

from conftest import run_ticks
from stage5 import rows, seed_activity


@pytest.mark.parametrize("title, expected", [
    ("https://example.invalid/api/org/abc?path=%2Ffake.pdf", "(주소)"),
    ("file:///C:/Fake Folder/a.pdf", "(주소)"),
    ("www.example.invalid/x - Whale", "(주소) - Whale"),
    ("example.invalid/a/b", "(주소)"),
    ("받기 http://example.invalid/x", "받기 (주소)"),
    ("Claude", "Claude"), ("report.docx - Word", "report.docx - Word"),
    ("가짜 과제 1/2 정리", "가짜 과제 1/2 정리"), (None, None)])
def test_mask(title, expected):
    from deskmate.privacy import mask_address

    assert mask_address(title) == expected


def test_not_recorded(recorder, probe, clock, store, data_dir):
    probe.app, probe.title = "claude.exe", "https://example.invalid/secretid"
    run_ticks(recorder, clock, 1)
    assert [r["title"] for r in rows_of(data_dir, "records")] == ["(주소)"]


def rows_of(data_dir, table):
    return [{"title": r[0], "ts": r[1]} for r in rows(data_dir, table, "title, ts")]


def test_preview_then_apply(store, data_dir, clock):
    from deskmate import titles

    seed_activity(store, clock.now(), 0.25, app="claude.exe", title="https://example.invalid/a")
    before = rows_of(data_dir, "records")
    found = titles.preview(store)
    assert found == [("records", "https://example.invalid/a", "(주소)", 3)]
    assert rows_of(data_dir, "records") == before
    assert titles.apply(store) == 3
    after = rows_of(data_dir, "records")
    assert [r["ts"] for r in after] == [r["ts"] for r in before]
    assert {r["title"] for r in after} == {"(주소)"} and titles.preview(store) == []
