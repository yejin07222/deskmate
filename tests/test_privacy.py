"""요구사항 7 — 제외 목록 비교."""
import pytest


@pytest.mark.parametrize("app, excluded", [
    ("kakaotalk.exe", "KakaoTalk.exe"),
    ("KakaoTalk.exe", "kakaotalk"),
    ("KAKAOTALK", "kakaotalk.exe"),
])
def test_excluded_app_title_removed(app, excluded):
    from deskmate.privacy import redact_title

    assert redact_title(app, "대화방", (excluded,)) is None


def test_other_app_title_kept():
    from deskmate.privacy import redact_title

    assert redact_title("notepad.exe", "메모", ("KakaoTalk.exe",)) == "메모"
