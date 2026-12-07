"""트레이 아이콘과 미니 아이콘 따로 바꾸기 (PLAN.md ⑧). 가짜 그림만.

약속: POST /miniicon (token, file), POST /miniicon/reset. 파일 data/icons/mini_<rec|pause|study>.png (56px).
mini.icon_path(store), mini.flatten(image) -> RGB (투명한 곳은 mini.KEY).
"""
import io

import pytest
from PIL import Image

from test_app_icon import DOTS
from test_edit import app, page, post, request  # noqa: F401  (app 은 fixture)
from test_icon_view import picture, upload


def clear_picture(size=(100, 100)):
    """왼쪽 위 구석은 투명, 나머지는 빨강."""
    image = Image.new("RGBA", size, (200, 30, 30, 255))
    for x in range(20):
        for y in range(20):
            image.putpixel((x, y), (0, 0, 0, 0))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def mini_file(data_dir, state):
    return data_dir / "icons" / f"mini_{state}.png"


def test_upload_makes_three_files(app, data_dir):
    assert upload(app, "/miniicon", clear_picture()) == 303
    for state, color in DOTS.items():
        with Image.open(mini_file(data_dir, state)) as image:
            assert image.size == (56, 56) and image.mode == "RGBA"
            assert image.getpixel((2, 2))[3] == 0                      # 투명이 남는다
            assert image.getpixel((40, 10)) == (200, 30, 30, 255)
            assert image.getpixel((45, 45))[:3] == color and image.getpixel((45, 45))[3] == 255
    assert not list((data_dir / "icons").glob("app_*"))               # 트레이는 그대로


def test_separate_from_tray(app, data_dir):
    assert upload(app, "/appicon", picture()) == 303
    assert not list((data_dir / "icons").glob("mini_*"))
    assert upload(app, "/miniicon", clear_picture()) == 303
    assert post(app, "/miniicon/reset") == 303
    assert not list((data_dir / "icons").glob("mini_*")) and (data_dir / "icons" / "app_rec.ico").is_file()
    assert upload(app, "/miniicon", clear_picture()) == 303
    assert post(app, "/appicon/reset") == 303
    assert mini_file(data_dir, "rec").is_file() and not list((data_dir / "icons").glob("app_*"))


def test_icon_choice(app, store, data_dir):
    from deskmate import mini

    assert mini.icon_path(store).name == "tray_rec_32.png"
    assert upload(app, "/appicon", picture()) == 303
    assert mini.icon_path(store) == data_dir / "icons" / "app_rec.ico"     # 트레이를 따라간다
    assert upload(app, "/miniicon", clear_picture()) == 303
    assert mini.icon_path(store) == mini_file(data_dir, "rec")
    assert post(app, "/miniicon/reset") == 303
    assert mini.icon_path(store) == data_dir / "icons" / "app_rec.ico"


def test_settings_two_sections(app):
    text = request(app, "GET", "/settings")[2].decode("utf-8")
    assert '<span class="name">트레이 아이콘</span>' in text
    assert '<span class="name">미니 아이콘</span>' in text
    assert "DeskMate 아이콘" not in text
    for action in ("/appicon/pick", "/appicon/reset", "/miniicon/pick", "/miniicon/reset"):
        assert f'action="{action}"' in text
    assert 'type="file"' not in text


@pytest.mark.parametrize("data", [b"not a picture", picture(fmt="GIF"),
                                  picture() + b"0" * (5 * 1024 * 1024)])
def test_refused(app, data_dir, data):
    assert upload(app, "/miniicon", data) in (400, 413)
    assert upload(app, "/miniicon", picture(), token="x") == 403
    assert not (data_dir / "icons").exists()


def test_server_reads_large_upload():
    from deskmate import web

    assert web.body_limit("/miniicon") > 5 * 1024 * 1024


def test_flatten():
    from deskmate import mini

    image = Image.new("RGBA", (3, 1))
    image.putpixel((0, 0), (0, 0, 0, 0))
    image.putpixel((1, 0), (200, 30, 30, 100))     # 절반 미만: 비운다
    image.putpixel((2, 0), (200, 30, 30, 140))     # 절반 이상: 색 그대로, 불투명
    flat = mini.flatten(image)
    assert flat.mode == "RGB"
    assert [flat.getpixel((x, 0)) for x in range(3)] == [mini.KEY, mini.KEY, (200, 30, 30)]


def test_size_is_fixed():
    from deskmate import mini

    assert mini.SIZE == 56
