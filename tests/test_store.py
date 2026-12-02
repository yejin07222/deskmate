"""요구사항 6, 7 — 저장 위치와 디스크에 남는 내용."""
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
    """7: 제외한 앱의 앞 창 제목·곡 제목은 DB 바이트에도 없다."""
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
    """46-F: 걸린 틱의 앱 이름·창 제목·곡 제목과 걸린 단어는 DB 바이트에 없다."""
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
