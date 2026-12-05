"""메인 창의 탭 (PLAN.md). 약속: POST /tab (tab=todos|calendar|screentime)."""
from test_edit import app, page, post, request  # noqa: F401  (app 은 fixture)


def test_tabs(app):
    text = page(app)
    footer = text[text.index("<footer"):]
    for label in ("할 일", "캘린더", "스크린타임"):
        assert f">{label}</button>" in footer
    assert post(app, "/window", page="calendar") == 404


def test_tab_is_kept(app):
    assert post(app, "/tab", tab="calendar") == 303
    for _ in range(2):
        text = page(app)
        assert '<table class="month">' in text and 'id="todos"' not in text
        assert "<title>DeskMate</title>" in text and "<footer" in text
    assert post(app, "/tab", tab="screentime") == 303
    assert "/screentime/week" in page(app)
    assert post(app, "/tab", tab="todos") == 303
    text = page(app)
    assert 'id="todos"' in text and "그냥 공부 시작" in text


def test_unknown_tab(app):
    assert post(app, "/tab", tab="x") == 400
