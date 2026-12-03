"""색 테마 (PLAN.md 8).

약속: page.THEMES = {이름: (보일 이름, {색 변수: "#rrggbb"})}, 변수 bg text title button
button_text panel urgent 를 포함. POST /theme (name). <body data-theme="이름">.
"""
import re
from urllib.parse import urlencode

import pytest

from stage3 import Opener

NAMES = ("mint", "ash", "lime", "cream")


@pytest.fixture
def app(cfg, store, clock):
    from deskmate import web

    return web.App(store, cfg, clock, Opener(), lambda: ())


def request(app, method="GET", route="/", **form):
    headers = {"Host": f"127.0.0.1:{app.cfg.web_port}"}
    return app.handle(method, route, headers, urlencode(form).encode())


def post(app, route, **form):
    return request(app, "POST", route, **{"token": app.token, **form})[0]


def theme_of(app, route="/"):
    return re.search(r'<body data-theme="(\w+)"', request(app, route=route)[2].decode())[1]


def test_choose_and_keep(app, store, cfg, clock):
    """C-1"""
    from deskmate import web

    assert theme_of(app) == "mint"
    settings = request(app, route="/settings")[2].decode()
    for label in ("민트회색", "애쉬그레이", "블랙+라임", "크림"):
        assert f">{label}</button>" in settings
    assert post(app, "/theme", name="lime", token="x") == 403
    assert post(app, "/theme", name="neon") == 400 and theme_of(app) == "mint"
    assert post(app, "/theme", name="lime") == 303
    store.wipe_all()
    again = web.App(store, cfg, clock, Opener(), lambda: ())
    assert theme_of(again) == "lime"


def test_state_changes(app):
    """C-1: 열려 있는 다른 화면도 새로 그린다."""
    before = request(app, route="/state")[2]
    post(app, "/theme", name="ash")
    assert request(app, route="/state")[2] != before


@pytest.mark.parametrize("route", ["/", "/settings", "/decisions", "/label", "/wipe",
                                   "/help/hotkeys", "/help/records", "/help/about"])
def test_every_page(app, route):
    """C-2"""
    post(app, "/theme", name="cream")
    assert theme_of(app, route) == "cream"


@pytest.mark.parametrize("name, colors", [
    ("mint", ("#fcfdfc", "#302c29", "#7a828b", "#8fb8aa", "#12302a")),
    ("ash", ("#efefec", None, "#6b6b68", "#8f9e98", None)),
    ("lime", ("#232323", "#e4e4e2", "#0d0d0d", "#a9b27c", "#1c1c1b")),
    ("cream", ("#fffaf3", None, "#8a7563", "#b06026", "#ffffff")),
])
def test_colors(name, colors):
    """C-3"""
    from deskmate import page

    values = page.THEMES[name][1]
    for key, expected in zip(("bg", "text", "title", "button", "button_text"), colors):
        assert expected is None or values[key] == expected, key


def luminance(color):
    parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("behind", ["bg", "panel"])
def test_urgent_readable(name, behind):
    """C-4"""
    from deskmate import page

    values = page.THEMES[name][1]
    low, high = sorted((luminance(values["urgent"]), luminance(values[behind])))
    assert (high + 0.05) / (low + 0.05) >= 4.5


def test_cream_button_readable():
    """C-4"""
    from deskmate import page

    values = page.THEMES["cream"][1]
    low, high = sorted((luminance(values["button"]), luminance(values["button_text"])))
    assert (high + 0.05) / (low + 0.05) >= 4.5


def test_only_colors_differ(app):
    """C-5"""
    from deskmate import page

    assert tuple(page.THEMES) == NAMES
    keys = set(page.THEMES["mint"][1])
    assert all(set(values) == keys for _, values in page.THEMES.values())
    assert all(re.fullmatch(r"#[0-9a-f]{6}", v)
               for _, values in page.THEMES.values() for v in values.values())
    blocks = re.findall(r"body\[data-theme=\w+\]\{([^}]*)\}", page.STYLE)
    assert len(blocks) == 4
    assert all(line.startswith("--") for block in blocks for line in block.split(";") if line)
    rules = re.sub(r"body\[data-theme=\w+\]\{[^}]*\}", "", page.STYLE)
    assert not re.findall(r"#[0-9a-f]{6}", rules)  # 색은 변수로만
