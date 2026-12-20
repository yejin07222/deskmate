"""목록 모양 (PLAN.md 나). 가짜 데이터만."""
import re

from test_edit import app, page, post, row  # noqa: F401  (app 은 fixture)
from stage3 import add_todo


def header(text, group):
    return re.search(rf'<li class="group" data-group="{group}">(.*?)</li>', text, re.S)[1]


def test_band_and_count(app, store):
    add_todo(store, "가짜 일")
    text = page(app)
    for group in ("today", "week", "long"):
        assert re.search(r'<span class="count">\(\d+\)</span>', header(text, group)), group
    style = re.search(r"<style>(.*?)</style>", text, re.S)[1]
    band = re.search(r"\.group\{([^}]*)\}", style)[1]
    assert "background:var(--title)" in band and "color:var(--title_text)" in band
    assert re.search(r"\.count\{[^}]*margin-left:auto", style)


def test_title_one_line(app, store):
    add_todo(store, "가짜 긴 제목 " * 20)
    style = re.search(r"<style>(.*?)</style>", page(app), re.S)[1]
    title = re.search(r"\n\.title\{([^}]*)\}", style)[1]
    for rule in ("white-space:nowrap", "overflow:hidden", "text-overflow:ellipsis"):
        assert rule in title


def test_note_is_left_and_course(app, store):
    from deskmate import todos

    key = todos.add(store, "가짜 일", due="2026-12-08T23:59", course="가짜과목")
    store.set_setting("fold_long", "0")
    note = re.search(r'<span class="note">(.*?)</span></summary>', row(app, "가짜 일"), re.S)[1]
    assert re.sub(r"<[^>]+>", "", note).startswith("D-") and note.count("  ") == 1
    assert "직접 추가" not in page(app).split("<footer")[0].split('id="todos"')[1] and key


def test_long_folded_at_first(app, store):
    add_todo(store, "가짜 마감 없는 일")
    store.set_setting("fold_long", "")  # 처음 설치한 상태
    assert "가짜 마감 없는 일" not in page(app) and "(1)" in header(page(app), "long")
    assert post(app, "/fold", group="long") == 303
    assert "가짜 마감 없는 일" in page(app)
    post(app, "/fold", group="long")
    assert "가짜 마감 없는 일" not in page(app)
