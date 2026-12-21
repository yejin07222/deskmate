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


# 요구사항 46 — 기록 제외 단어. 가짜 단어만 쓴다.
WORDS = ("SecretApp", "비밀일기")


@pytest.mark.parametrize("text, excluded", [
    # A: 영어는 대소문자 무시, 단어 단위
    ("SecretApp - Chrome", True),
    ("secretapp - chrome", True),
    ("MySecretApplication", False),
    # B: 한글이 든 단어는 포함만 되면 일치
    ("비밀일기를 쓰자", True),
    ("내비밀일기장", True),
    # C: 프로그램 이름도 같은 규칙
    ("secretapp.exe", True),
    ("mysecretapplication.exe", False),
])
def test_has_excluded_word(text, excluded):
    from deskmate.privacy import has_excluded_word

    assert has_excluded_word(text, WORDS) is excluded


@pytest.mark.parametrize("text, excluded", [
    ("my SecretApp", True),
    ("my-secretapp-notes", True),
    ("secretapp_v2.txt", True),
    ("SecretApp설정", True),
    ("SecretApp2", False),
    ("2SecretApp", False),
])
def test_english_word_boundaries(text, excluded):
    """계획의 일치 규칙: 영문자와 숫자가 붙어 있지 않아야 한다."""
    from deskmate.privacy import has_excluded_word

    assert has_excluded_word(text, WORDS) is excluded


@pytest.mark.parametrize("words", [(), ("",), ("   ",)])
def test_blank_words_match_nothing(words):
    from deskmate.privacy import has_excluded_word

    assert has_excluded_word("메모 - 메모장", words) is False
