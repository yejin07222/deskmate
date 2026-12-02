"""요구사항 12 — 한국 시간 변환."""
from datetime import datetime

import pytest

from conftest import KST


@pytest.mark.parametrize("text, expected", [
    ("2026-12-10T14:59:00Z", "2026-12-10T23:59:00+09:00"),
    ("2026-12-10T15:00:00Z", "2026-12-11T00:00:00+09:00"),
    ("2026-12-31T20:00:00Z", "2027-01-01T05:00:00+09:00"),
    ("2026-12-10T09:59:00-05:00", "2026-12-10T23:59:00+09:00"),
    ("2026-12-10", "2026-12-10T23:59:00+09:00"),
    ("2026-12-10 15:00", "2026-12-10T15:00:00+09:00"),
])
def test_parse_due(text, expected):
    from deskmate.times import parse_due

    result = parse_due(text)
    assert result.isoformat() == expected
    assert result.utcoffset() == KST.utcoffset(datetime(2026, 1, 1))


@pytest.mark.parametrize("text", [None, ""])
def test_no_due_stays_none(text):
    from deskmate.times import parse_due

    assert parse_due(text) is None
