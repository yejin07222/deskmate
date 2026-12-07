"""DeskMate 아이콘 바꾸기 (PLAN.md ④-2). 가짜 그림만. 실제 트레이는 없다.

약속: POST /appicon (token, file), POST /appicon/reset. 파일은 data/icons/app_<rec|pause|study>.ico.
tray.Controls.icon_file() 은 트레이가 읽을 사용자 아이콘 경로, 없으면 None.
"""
import io
import re

import pytest
from PIL import Image

from test_edit import app, page, post, request  # noqa: F401  (app 은 fixture)
from test_icon_view import picture, upload

DOTS = {"rec": (0x7a, 0x82, 0x8b), "pause": (0xa3, 0x9c, 0x95), "study": (0x8f, 0xb8, 0xaa)}
PHOTO = (200, 30, 30)


def pixels(data, size):
    with Image.open(io.BytesIO(data)) as icon:
        assert {(16, 16), (32, 32)} <= set(icon.info["sizes"])
        return icon.ico.getimage((size, size)).convert("RGB")


def favicon(app):
    href = re.search(r'<link rel="icon" href="([^"]+)">', page(app))[1]
    status, headers, body = request(app, "GET", href)
    assert status == 200 and headers["Content-Type"] == "image/x-icon"
    return href, body


def controls(store, clock):
    from deskmate import tray

    return tray.Controls(store, clock, None)


def test_files_and_dots(app, data_dir):
    assert upload(app, "/appicon", picture(color=PHOTO)) == 303
    for state, color in DOTS.items():
        data = (data_dir / "icons" / f"app_{state}.ico").read_bytes()
        for size, dot in ((16, 13), (32, 26)):
            image = pixels(data, size)
            assert image.getpixel((dot, dot)) == color
            assert image.getpixel((2, 2)) == PHOTO


def test_follows_state(app, store, clock, data_dir):
    from deskmate import control

    assert controls(store, clock).icon_file() is None
    assert favicon(app)[0] == "/favicon.ico"
    assert upload(app, "/appicon", picture(color=PHOTO)) == 303
    seen = []
    for state, paused, study in (("rec", False, False), ("study", False, True),
                                 ("pause", True, True)):
        control.set_paused(store, paused, clock.now())
        control.set_hand_study(store, study)
        path = data_dir / "icons" / f"app_{state}.ico"
        assert controls(store, clock).icon_file() == path
        href, body = favicon(app)
        assert body == path.read_bytes()
        seen.append(href)
    assert len(set(seen)) == 3


def test_reset(app, store, clock, data_dir):
    assert upload(app, "/appicon", picture()) == 303
    assert post(app, "/appicon/reset") == 303
    assert not list((data_dir / "icons").glob("app_*"))
    assert controls(store, clock).icon_file() is None and favicon(app)[0] == "/favicon.ico"


def test_settings_forms(app):
    text = request(app, "GET", "/settings")[2].decode("utf-8")
    assert 'action="/appicon/pick"' in text and 'action="/appicon/reset"' in text


@pytest.mark.parametrize("data", [b"not a picture", picture(fmt="GIF"),
                                  picture() + b"0" * (5 * 1024 * 1024)])
def test_refused(app, data_dir, data):
    assert upload(app, "/appicon", data) in (400, 413)
    assert upload(app, "/appicon", picture(), token="x") == 403
    assert not (data_dir / "icons").exists()


def test_server_reads_large_upload():
    from deskmate import web

    assert web.body_limit("/appicon") > 5 * 1024 * 1024
