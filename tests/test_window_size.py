"""창 크기 (PLAN.md ⑥-1). 실제 Edge나 창은 없다.

약속: appwindow.show(..., profile=폴더, rect=(x, y, w, h) | None), appwindow.load_rect(폴더),
appwindow.save_rect(폴더, rect), appwindow.Tracker(폴더, read).step().
"""
from pathlib import Path

import pytest

EDGE = r"C:\Fake\msedge.exe"
PROFILE = Path(r"C:\Fake\data\edge-profile")


def opened(**kw):
    from deskmate import appwindow

    calls, resized = [], []
    appwindow.show("http://x/", "DeskMate", focus=lambda title: False, edge=lambda: EDGE,
                   run=calls.append, fallback=lambda url: None, resize=resized.append, **kw)
    return calls, resized


def test_profile_with_saved_rect():
    calls, resized = opened(profile=PROFILE, rect=(30, 40, 400, 640))
    assert calls == [[EDGE, "--app=http://x/", "--window-size=400,640", "--window-position=30,40",
                      f"--user-data-dir={PROFILE}", "--no-first-run",
                      "--no-default-browser-check"]]
    assert resized == []


def test_profile_without_saved_rect():
    calls, _ = opened(profile=PROFILE, rect=None)
    assert "--window-size=360,600" in calls[0]
    assert not any(a.startswith("--window-position") for a in calls[0])


def test_save_and_load(tmp_path):
    from deskmate import appwindow

    assert appwindow.load_rect(tmp_path) is None
    appwindow.save_rect(tmp_path, (10, 20, 400, 640))
    assert appwindow.load_rect(tmp_path) == (10, 20, 400, 640)


@pytest.mark.parametrize("text", ["", "{", "[1, 2]", "[1, 2, 3, 4, 5]", '["a", 1, 400, 640]',
                                  "[10, 20, 50, 640]", "[10, 20, 400, 99999]",
                                  "[-32000, -32000, 400, 640]"])
def test_bad_file_is_default(tmp_path, text):
    from deskmate import appwindow

    (tmp_path / "window.json").write_text(text, encoding="utf-8")
    assert appwindow.load_rect(tmp_path) is None


def test_tracker_saves_when_stable(tmp_path):
    from deskmate import appwindow

    reads = iter([(1, 2, 400, 640), (1, 2, 400, 640), None, (5, 6, 420, 660), (7, 8, 430, 670),
                  (7, 8, 430, 670), (-32000, -32000, 199, 34), (-32000, -32000, 199, 34)])
    tracker, saved = appwindow.Tracker(tmp_path, lambda: next(reads)), []
    for _ in range(8):
        tracker.step()
        saved.append(appwindow.load_rect(tmp_path))
    assert saved == [None, (1, 2, 400, 640), (1, 2, 400, 640), (1, 2, 400, 640),
                     (1, 2, 400, 640), (7, 8, 430, 670), (7, 8, 430, 670), (7, 8, 430, 670)]
