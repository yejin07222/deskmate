"""요구사항 6, 7 — 저장 위치와 디스크에 남는 내용."""
import pytest

from conftest import ROOT, db_bytes, make_config, run_ticks

SKIP = {".git", ".venv", "__pycache__", ".pytest_cache"}


def _files(base):
    return {p for p in base.rglob("*") if p.is_file() and not SKIP & set(p.parts)}


def test_only_sqlite_in_data_dir(tmp_path, data_dir, probe, clock, monkeypatch):
    """6: 새로 생기는 파일은 data/ 아래 .db(+ -wal/-shm)뿐."""
    from deskmate.recorder import Recorder
    from deskmate.store import Store

    monkeypatch.chdir(tmp_path)
    before_tmp, before_root = _files(tmp_path), _files(ROOT)

    store = Store.open(data_dir)
    recorder = Recorder(make_config(data_dir), store, probe, clock)
    run_ticks(recorder, clock, 3)
    created_open = _files(tmp_path) - before_tmp
    store.close()
    created = created_open | (_files(tmp_path) - before_tmp)

    assert any(p.name.endswith(".db") for p in created)
    for path in created:
        assert path.parent == data_dir, path
        assert path.name.endswith((".db", ".db-wal", ".db-shm")), path
    assert _files(ROOT) - before_root == set()


def test_excluded_title_not_on_disk(data_dir, probe, clock):
    """7: 제외한 앱의 앞 창 제목과 곡 제목은 DB 바이트에도 없다."""
    from deskmate.models import AudioSource
    from deskmate.recorder import Recorder
    from deskmate.store import Store

    from conftest import all_records

    window_secret, song_secret = "비밀대화방-XYZZY", "비밀곡제목-PLUGH"
    cfg = make_config(data_dir, exclude_apps=("KakaoTalk.exe",))
    probe.app, probe.title = "kakaotalk.exe", window_secret
    probe.audio = (AudioSource("kakaotalk.exe", song_secret),)

    store = Store.open(data_dir)
    run_ticks(Recorder(cfg, store, probe, clock), clock, 3)
    rows = all_records(store)
    store.close()

    assert len(rows) == 3
    for row in rows:
        assert (row.app, row.title) == ("kakaotalk.exe", None)
        assert [(a.app, a.title) for a in row.audio] == [("kakaotalk.exe", None)]
    raw = db_bytes(data_dir)
    assert window_secret.encode() not in raw
    assert song_secret.encode() not in raw


def test_excluded_word_tick_not_on_disk(data_dir, probe, clock):
    """46-F: 걸린 틱의 앱 이름과 창 제목과 곡 제목과 걸린 단어는 DB 바이트에 없다."""
    from deskmate.models import AudioSource
    from deskmate.recorder import Recorder
    from deskmate.store import Store

    from conftest import all_records

    cfg = make_config(data_dir, exclude_words=("SecretApp", "비밀일기"))
    store = Store.open(data_dir)
    recorder = Recorder(cfg, store, probe, clock)

    # 앞 창이 걸리는 틱
    probe.app, probe.title = "frontapp-XYZZY.exe", "SecretApp 창제목-PLUGH"
    probe.audio = (AudioSource("player-QUUX.exe", "곡제목-FROB"),)
    run_ticks(recorder, clock, 2)
    # 소리 쪽만 걸리는 틱
    probe.app, probe.title = "otherapp-GRUE.exe", "창제목-ZORK"
    probe.audio = (AudioSource("music-WUMPUS.exe", "내비밀일기장 곡-NITFOL"),)
    run_ticks(recorder, clock, 2)

    rows = all_records(store)
    store.close()

    assert [r.reason for r in rows] == ["excluded"] * 4
    raw = db_bytes(data_dir)
    for marker in ("XYZZY", "PLUGH", "QUUX", "FROB", "GRUE", "ZORK", "WUMPUS", "NITFOL"):
        assert marker.encode() not in raw, marker
    assert b"secretapp" not in raw.lower()
    assert "비밀일기".encode() not in raw


# 3단계 — 20-C
def test_excluded_window_text_never_reaches_db(data_dir, store, probe, clock):
    from conftest import T0, db_bytes, make_config
    from deskmate.recorder import Recorder
    from stage3 import add_todo, show, start, win

    cfg = make_config(data_dir, exclude_apps=("KakaoTalk.exe",), exclude_words=("SecretApp",))
    recent = [(r"C:\SecretApp\plain.docx", T0), (r"C:\ok\visible.docx", T0)]
    recorder = Recorder(cfg, store, probe, clock, recent=lambda: recent)
    start(store, add_todo(store), clock)
    chat = win("kakaotalk.exe", "chatsecret-QQQ.docx")
    show(probe, win("winword.exe", "visible.docx - Word"),
         chat, win("notepad.exe", "SecretApp hidden-ZZZ.txt"),
         win("winword.exe", "plain.docx - Word"))
    recorder.tick()
    clock.advance(5)
    show(probe, chat, win("winword.exe", "visible.docx - Word"))
    recorder.tick()

    raw = db_bytes(data_dir)
    assert b"visible.docx" in raw  # 걸리지 않은 창은 남고 틱도 버리지 않는다
    for secret in (b"chatsecret-QQQ", b"hidden-ZZZ", b"SecretApp"):
        assert secret not in raw, secret


# 4단계 — 22-F, 22-J
@pytest.mark.parametrize("where", ["url", "encoded_url", "removed_value"])
def test_excluded_word_in_history_never_reaches_db(tmp_path, data_dir, store, probe, clock, where):
    """22-F: 주소가 걸리면 행도 지운다."""
    from urllib.parse import quote

    from stage4 import Web

    cfg = make_config(data_dir, exclude_words=("SecretApp", "비밀일기"))
    web = Web(tmp_path / "web", cfg, store, probe, clock)
    address = "https://site.example.com/MARK-XYZZY"
    if where == "url":
        address += "/SecretApp"
    elif where == "encoded_url":
        address += "?q=" + quote("비밀일기")
    else:  # 46번 검사는 지우기 전 주소에 한다
        address += "?token=SecretApp"
    web.visit(address, "가짜 문서")
    web.start()
    web.tab("가짜 문서", 1)
    web.resolve()

    assert store.web_tabs() == []
    raw = db_bytes(data_dir)
    for secret in (b"MARK-XYZZY", b"secretapp", quote("비밀일기").encode(), "비밀일기".encode()):
        assert secret.lower() not in raw.lower(), secret


def test_excluded_tab_title_never_reaches_db(tmp_path, data_dir, store, probe, clock):
    """22-F"""
    from stage4 import Web

    web = Web(tmp_path / "web", make_config(data_dir, exclude_words=("SecretApp",)),
              store, probe, clock)
    web.start()
    web.see("SecretApp 탭-XYZZY", 1)
    web.resolve()

    assert store.web_tabs() == []
    assert b"XYZZY" not in db_bytes(data_dir)


def test_removed_url_values_never_reach_db(tmp_path, data_dir, store, probe, clock):
    """22-J"""
    from stage4 import Web, web_opened

    web = Web(tmp_path / "web", make_config(data_dir), store, probe, clock)
    web.start()
    web.see("가짜 문서", 2, address="https://user:PASS-QQQ@site.example.com/p"
                                "?access_token=TOK-ZZZ&page=2#FRAG-WWW")
    web.resolve()
    web.close()
    opener, number = web.launch()

    cleaned = "https://site.example.com/p?page=2"
    assert web_opened(opener) == [cleaned]
    items = {r["item"] for r in store.launch_items(number) if r["kind"] == "web"}
    assert items == {cleaned}
    raw = db_bytes(data_dir)
    for secret in (b"PASS-QQQ", b"TOK-ZZZ", b"FRAG-WWW"):
        assert secret not in raw, secret


# 5단계 — 38
def test_stage5_tables(store, data_dir):
    from lms_fakes import query

    expected = {
        "decisions": {"ts", "observed", "action", "reason", "suggestion_id"},
        "suggestions": {"id", "ts", "kind", "situation", "target", "action", "level",
                        "message", "delivery", "reaction", "reaction_ts", "via", "launch_id"},
        "routines": {"id", "kind", "value", "unit", "weekday", "minute", "duration_min",
                     "days", "found_ts", "answer", "answered_ts", "active"},
        "settings": {"key", "value"},
    }
    for table, columns in expected.items():
        assert {c[1] for c in query(data_dir, f"PRAGMA table_info({table})")} == columns, table
