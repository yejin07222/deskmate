"""색 견본 (PLAN.md ⑩-3). 테마마다 바탕·제목 줄·버튼 색 세 줄 띠와 이름.

약속: <button class="swatch [on]" aria-label="이름"><i class="band b1"></i><i class="band b2"></i>
<i class="band b3"></i><span class="name">이름</span></button>. 띠 색은 --<테마>-bg/-title/-button 변수.
"""
import re

from test_edit import app  # noqa: F401  (app 은 fixture)
from ui_helpers import get, press

NAMES = ("민트회색", "애쉬그레이", "블랙+라임", "크림")


def swatches(text):
    return [(name, bool(on)) for on, name in re.findall(
        r'<button class="swatch( on)?" aria-label="[^"]*"><i class="band b1"></i>'
        r'<i class="band b2"></i><i class="band b3"></i><span class="name">([^<]*)</span></button>',
        text)]


def test_swatches(app, store):
    text = get(app)
    assert swatches(text) == [(n, n == "민트회색") for n in NAMES] and "색 테마:" not in text
    assert press(app, text, r'<span class="name">블랙\+라임</span>') == 303
    assert store.get_setting("theme") == "lime"
    assert swatches(get(app)) == [(n, n == "블랙+라임") for n in NAMES]


def test_colors_come_from_variables():
    from deskmate import page

    for name, (_, values) in page.THEMES.items():
        for variable, key in (("bg", "bg"), ("title", "title"), ("button", "button")):
            for block in re.findall(r"body\[data-theme=\w+\]\{([^}]*)\}", page.STYLE):
                assert f"--{name}-{variable}:{values[key]}" in block
    assert re.search(r"\.swatch \.b1\{[^}]*var\(--mint-bg\)", page.STYLE) or "--mint-bg" in page.STYLE
    assert re.search(r"\.swatch\.on\{[^}]*border[^}]*\}", page.STYLE)
