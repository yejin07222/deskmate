"""아이콘 줄 (PLAN.md ⑩-4). 미리보기, [바꾸기](바로 파일 고르기), [되돌리기].

약속: <div class="row iconrow"><img class="pic" src="/preview/tray|mini?v=N" alt=""><span class="name">이름</span>
<span class="acts"> 올리기 폼(<label class="btn">바꾸기<input type="file" hidden data-auto>) + 되돌리기 폼.
GET /preview/tray, /preview/mini 는 지금 아이콘 그림.
"""
import re

from test_edit import app, request  # noqa: F401  (app 은 fixture)
from test_icon_view import picture, upload
from test_mini_icon_files import clear_picture
from ui_helpers import get


def row(text, name):
    found = re.search(r'<div class="row iconrow"><img class="pic" src="(/preview/\w+\?v=\d+)" alt="">'
                      rf'<span class="name">{name}</span><span class="acts">(.*?)</span></div>', text, re.S)
    assert found, name
    return found[1], found[2]


def test_rows(app, data_dir):
    text = get(app)
    for name, action in (("트레이 아이콘", "/appicon"), ("미니 아이콘", "/miniicon")):
        src, acts = row(text, name)
        assert f'<form method="post" action="{action}" enctype="multipart/form-data">' in acts
        assert re.search(r'<label class="btn">바꾸기<input type="file" name="file" '
                         r'accept="\.png,\.jpg,\.jpeg" hidden data-auto></label>', acts)
        assert ">바꾸기</button>" not in acts and 'required' not in acts
        assert f'action="{action}/reset"' in acts and ">되돌리기</button>" in acts
        status, headers, body = request(app, "GET", src)
        assert status == 200 and headers["Content-Type"] in ("image/png", "image/x-icon") and body


def test_preview_follows_choice(app, data_dir, store):
    from deskmate import mini

    before, _ = row(get(app), "미니 아이콘")
    assert request(app, "GET", before)[2] == mini.icon_path(store).read_bytes()
    assert upload(app, "/miniicon", clear_picture()) == 303
    after, _ = row(get(app), "미니 아이콘")
    assert after != before
    assert request(app, "GET", after)[2] == (data_dir / "icons" / "mini_rec.png").read_bytes()
    assert upload(app, "/appicon", picture()) == 303
    tray, _ = row(get(app), "트레이 아이콘")
    assert request(app, "GET", tray)[2] == (data_dir / "icons" / "app_rec.ico").read_bytes()
    assert request(app, "GET", "/preview/other")[0] == 404


def test_picking_uploads_at_once():
    from deskmate import page

    assert "data-auto" in page.SCRIPT and "form.submit()" in page.SCRIPT
    assert page.POLICY.count(page._hash(page.SCRIPT)) == 1
