"""요구사항 3, 5 — 자리 비움 / 읽기·손공부 판단."""
import pytest

from conftest import T0

PDF = ("acrord32.exe", "운영체제 3강.pdf - Adobe Acrobat Reader")
OTHER = ("explorer.exe", "바탕 화면")


@pytest.mark.parametrize(
    "locked, idle, window, hand_study, expected",
    [
        pytest.param(True, 0, PDF, False, ("away", "lock"), id="3-lock"),
        pytest.param(False, 179, OTHER, False, ("active", "input"), id="3-179s"),
        pytest.param(False, 180, PDF, False, ("reading", "idle_study"), id="3-180s-pdf"),
        pytest.param(False, 180, OTHER, False, ("away", "idle_away"), id="3-180s-other"),
        pytest.param(False, 600, OTHER, True, ("reading", "hand_study"), id="5-hand-study"),
    ],
)
def test_decide_table(cfg, locked, idle, window, hand_study, expected):
    from deskmate.models import Sample
    from deskmate.presence import decide_presence

    sample = Sample(ts=T0, app=window[0], title=window[1], idle_seconds=idle,
                    locked=locked, audio=())
    assert tuple(decide_presence(sample, cfg, hand_study)) == expected
