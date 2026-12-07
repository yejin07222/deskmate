"""아이콘 줄 (PLAN.md ⑩-4, ⑩-10). 미리보기, [바꾸기](DeskMate가 여는 열기 창), [되돌리기].

약속: <div class="row iconrow"><img class="pic" src="/preview/tray|mini?v=N" alt=""><span class="name">이름</span>
<span class="acts"> [바꾸기] 폼(POST /appicon/pick, /miniicon/pick) + 되돌리기 폼. 파일 칸은 없다.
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
        form = re.search(rf'<form method="post" action="{action}/pick">(.*?)</form>', acts, re.S)
        assert form and ">바꾸기</button>" in form[1]
        assert 'type="file"' not in acts and "data-auto" not in acts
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


def test_no_auto_upload_script():
    from deskmate import page

    assert "data-auto" not in page.SCRIPT
    assert page.POLICY.count(page._hash(page.SCRIPT)) == 1
