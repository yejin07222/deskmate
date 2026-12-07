"""아이콘 [바꾸기]를 DeskMate가 여는 열기 창으로 (PLAN.md ⑩-10). 가짜 그림만. 실제 창은 없다.

약속: web.App(..., pick=) — pick() 은 고른 파일 내용(bytes) 또는 None(취소).
POST /appicon/pick, /miniicon/pick (token) → /settings. POST /icon/pick (token, key, original=1 선택) → /.
화면에 type="file" 이 없다. pick 이 없으면 503. 토큰이 틀리거나 모르는 할 일이면 pick 을 부르지 않는다.
"""
import re

import pytest
from PIL import Image

from stage3 import Opener, add_todo
from test_edit import request, row
from test_icon_view import icon_file, picture
from test_mini_icon_files import clear_picture, mini_file


class Picker:
    """가짜 열기 창: 정해 둔 내용을 돌려주고 불린 횟수를 센다."""

    def __init__(self, data=None):
        self.data, self.calls = data, 0

    def __call__(self):
        self.calls += 1
        return self.data


def make_app(cfg, store, clock, picker):
    from deskmate import web

    return web.App(store, cfg, clock, Opener(), lambda: (), pick=picker)


def press(app, route, **form):
    status, headers, _ = request(app, "POST", route, **{"token": app.token, **form})
    return status, headers.get("Location")


def test_buttons_not_file_fields(cfg, store, clock):
    app = make_app(cfg, store, clock, Picker())
    key = add_todo(store, "가짜 아이콘 할 일")
    settings = request(app, "GET", "/settings")[2].decode("utf-8")
    for route in ("/appicon/pick", "/miniicon/pick"):
        form = re.search(rf'<form method="post" action="{route}">(.*?)</form>', settings, re.S)
        assert form and ">바꾸기</button>" in form[1]
    edit = row(app, "가짜 아이콘 할 일")
    form = re.search(r'<form method="post" action="/icon/pick">(.*?)</form>', edit, re.S)
    assert form and ">아이콘 바꾸기</button>" in form[1]
    assert f'name="key" value="{key}"' in form[1] and 'name="original" value="1"' in form[1]
    page = request(app, "GET", "/")[2].decode("utf-8")
    assert 'type="file"' not in settings + page and "data-auto" not in settings + page


def test_tray_and_mini(cfg, store, clock, data_dir):
    picker = Picker(picture())
    app = make_app(cfg, store, clock, picker)
    assert press(app, "/appicon/pick") == (303, "/settings")
    assert picker.calls == 1 and (data_dir / "icons" / "app_rec.ico").exists()
    assert not mini_file(data_dir, "rec").exists()

    picker.data = clear_picture()
    assert press(app, "/miniicon/pick") == (303, "/settings")
    assert picker.calls == 2
    with Image.open(mini_file(data_dir, "rec")) as image:
        assert image.size == (56, 56) and image.getpixel((2, 2))[3] == 0


@pytest.mark.parametrize("extra, size", [({}, (32, 32)), ({"original": "1"}, (60, 60))])
def test_todo_icon(cfg, store, clock, data_dir, extra, size):
    picker = Picker(picture())
    app = make_app(cfg, store, clock, picker)
    key = add_todo(store)
    assert press(app, "/icon/pick", key=key, **extra) == (303, "/")
    assert picker.calls == 1
    with Image.open(icon_file(data_dir, key)) as saved:
        assert saved.format == "PNG" and saved.size == size
    assert ' open' in row(app, "가짜")  # 편집 칸이 열린 채 돌아온다


def test_cancel_changes_nothing(cfg, store, clock, data_dir):
    picker = Picker(None)
    app = make_app(cfg, store, clock, picker)
    key = add_todo(store)
    assert press(app, "/appicon/pick")[0] == 303
    assert press(app, "/miniicon/pick")[0] == 303
    assert press(app, "/icon/pick", key=key)[0] == 303
    assert picker.calls == 3 and not (data_dir / "icons").exists()


@pytest.mark.parametrize("data, status", [(b"not a picture", 400), (picture(fmt="GIF"), 400),
                                          (picture() + b"0" * (5 * 1024 * 1024), 413)])
def test_refused_pictures(cfg, store, clock, data_dir, data, status):
    app = make_app(cfg, store, clock, Picker(data))
    key = add_todo(store)
    for route, form in (("/appicon/pick", {}), ("/miniicon/pick", {}), ("/icon/pick", {"key": key})):
        assert press(app, route, **form)[0] == status
    assert not (data_dir / "icons").exists()


def test_no_dialog_when_refused(cfg, store, clock, data_dir):
    picker = Picker(picture())
    app = make_app(cfg, store, clock, picker)
    key = add_todo(store)
    for route in ("/appicon/pick", "/miniicon/pick", "/icon/pick"):
        assert request(app, "POST", route, token="x", key=key)[0] == 403
    assert press(app, "/icon/pick", key="my:999")[0] == 404
    assert picker.calls == 0 and not (data_dir / "icons").exists()


def test_no_picker(cfg, store, clock):
    from deskmate import web

    app = web.App(store, cfg, clock, Opener(), lambda: ())
    assert press(app, "/appicon/pick")[0] == 503
