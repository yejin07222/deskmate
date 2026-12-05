"""창 제목 인식 (PLAN.md ③ W-1). 따로 창을 여는 기능은 탭으로 바뀌어 없앴다."""
import pytest


@pytest.mark.parametrize("title, own", [
    ("DeskMate 캘린더", True), ("DeskMate 스크린타임", True),
    ("DeskMate 캘린더 - Whale", True), ("DeskMate 스크린타임 외 페이지 2개 - Microsoft Edge", True),
    ("DeskMate 계획", False), ("DeskMate 캘린더 정리.txt - Whale", False)])
def test_own_window(title, own):
    from deskmate.windows import is_own_window

    assert is_own_window("msedge.exe", title) is own
