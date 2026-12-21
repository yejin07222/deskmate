"""19-정리, 19-제외 — 보내기 전에 가리고, 제외한 것은 보내지 않는다."""
import pytest

from stage3 import add_todo, audio, show, win
from stage5 import config
from stage6 import APP, VAGUE, FakeSDK, give_clue, make_recorder, results, watch


@pytest.mark.parametrize("text, secret, mark", [
    ("보기 https://site.example.com/a?b=1 끝", "site.example.com", "[주소]"),
    (r"C:\Users\fakeuser\Documents\report.docx - Word", "fakeuser", "[경로]"),
    ("/home/fakeuser/work/report.docx", "fakeuser", "[경로]"),
    ("받는 사람 someone@example.com", "someone@", "[이메일]"),
    ("연락 010-0000-1234", "0000-1234", "[전화]"),
    ("번호 12345678", "12345678", "[숫자]"),
    ("번호 123-456-789", "456", "[숫자]"),
    ("번호 123 456", "456", "[숫자]"),
    ("번호 123.456", "456", "[숫자]"),
])
def test_mask(text, secret, mark):
    from deskmate.sanitize import mask

    got = mask(text)
    assert secret not in got and mark in got


def test_mask_keeps_file_name_and_short_numbers():
    from deskmate.sanitize import mask

    assert "report.docx" in mask(r"C:\Users\fakeuser\Documents\report.docx - Word")
    assert mask("3주차 12345") == "3주차 12345"


def test_mask_cuts_at_80():
    from deskmate.sanitize import mask

    assert len(mask("가" * 200)) <= 80


SECRETS = ("site.example.com", "someone@example.com", "010-0000-1234", "12345678", "fakeuser")


def test_masked_in_request(data_dir, store, probe, clock):
    cfg = config(data_dir)
    add_todo(store, "가짜 정리 https://site.example.com/x")
    sdk = FakeSDK()
    recorder = make_recorder(cfg, store, probe, clock, sdk)
    title = (r"가짜과목A someone@example.com 010-0000-1234 12345678 C:\Users\fakeuser\a.txt "
             "https://site.example.com/y")  # 맨 앞 과목 이름이 단서 (제목은 80자까지만 남는다)
    watch(recorder, probe, clock, title, 330)

    assert sdk.requests
    for secret in SECRETS:
        assert secret not in sdk.sent, secret


def _excluded_config(data_dir):
    return config(data_dir, exclude_words=("비밀일기",), exclude_apps=("secretchat.exe",))


def test_excluded_items_never_sent(data_dir, store, probe, clock):
    """주변 창, 소리, 할 일, 과목에 걸린 것은 통째로 뺀다 (프로그램 이름도)."""
    from deskmate.models import AudioSource

    # 단어를 넣기 전에 저장된 주변 창
    from deskmate.recorder import Recorder

    before = Recorder(config(data_dir), store, probe, clock)
    watch(before, probe, clock, "비밀일기 옛 창", 30, app="diaryapp.exe")
    watch(before, probe, clock, "가짜 대화 상대", 30, app="secretchat.exe")

    cfg = _excluded_config(data_dir)
    add_todo(store, "비밀일기 정리")
    add_todo(store, "가짜 평범한 일", course="비밀일기 수업")
    add_todo(store)
    give_clue(store, clock, VAGUE)
    sdk = FakeSDK()
    recorder = make_recorder(cfg, store, probe, clock, sdk)
    probe.audio = (AudioSource("secretchat.exe", "가짜 통화"),)
    show(probe, win(APP, VAGUE))
    watch(recorder, probe, clock, VAGUE, 330)

    assert sdk.requests
    for secret in ("비밀일기", "secretchat", "diaryapp", "가짜 대화 상대", "가짜 통화"):
        assert secret not in sdk.sent, secret


@pytest.mark.parametrize("app, title", [
    ("secretchat.exe", "가짜 대화 상대"), (APP, "비밀일기 보기")])
def test_excluded_front_no_call(data_dir, store, probe, clock, app, title):
    add_todo(store)
    sdk = FakeSDK()
    recorder = make_recorder(_excluded_config(data_dir), store, probe, clock, sdk)
    watch(recorder, probe, clock, title, 420, app=app)

    assert sdk.requests == []


def test_word_added_after_storing_applies(data_dir, store, probe, clock):
    """예전에 답한 예시도 보내는 시점의 설정으로 다시 검사한다."""
    from deskmate import coach

    from stage3 import Opener
    from stage5 import Alerts

    cfg = config(data_dir)
    add_todo(store)
    recorder = make_recorder(cfg, store, probe, clock)
    alerts = Alerts()
    judge = recorder.judge
    teller = coach.Coach(store, cfg, clock, notify=alerts, opener=Opener(), judge=judge)
    watch(recorder, probe, clock, "비밀일기 모음", 150)
    teller.tick()
    ((number,),) = [(r["id"],) for r in store.suggestions() if r["kind"] == "classify"]
    assert coach.react(store, cfg, number, "other", clock.now(), (), Opener(), choice="study")

    give_clue(store, clock, VAGUE)
    sdk = FakeSDK()
    later = make_recorder(config(data_dir, exclude_words=("비밀일기",)), store, probe, clock, sdk)
    watch(later, probe, clock, VAGUE, 330)

    assert sdk.requests
    assert "비밀일기" not in sdk.sent
    assert results(store, clock, VAGUE)
