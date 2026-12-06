"""설정을 묶음으로 (PLAN.md ⑩-5). 색 띠 제목: <div class="group">이름</div>.

관리 / 보기 / 아이콘 / 기타 순서.
"""
import re

from test_edit import app  # noqa: F401  (app 은 fixture)
from ui_helpers import get

ORDER = ["관리", "보기", "아이콘", "기타"]


def sections(text):
    parts = re.split(r'<div class="group">([^<]*)</div>', text)
    return dict(zip(parts[1::2], parts[2::2])), parts[1::2]


def test_groups_and_contents(app):
    found, names = sections(get(app))
    assert names == ORDER
    assert 'class="name">관리 정도' in found["관리"] and 'class="name">기록<' in found["관리"]
    assert "반복 일" in found["관리"]
    assert 'class="name">색 테마' in found["보기"] and 'class="name">보기 방식' in found["보기"]
    assert "미니 아이콘 항상 맨 앞에" in found["보기"]
    assert "트레이 아이콘" in found["아이콘"] and "미니 아이콘</span>" in found["아이콘"]
    for part in ("이번 주에 배운 것", "설정 파일", "연결 상태", "결정 기록", "단축키 안내",
                 "기록 전부 지우기"):
        assert part in found["기타"], part
    assert "이번 주에 배운 것" not in found["관리"] + found["보기"] + found["아이콘"]


def test_group_look():
    from deskmate import page

    assert re.search(r"\.group\{[^}]*background:var\(--title\)", page.STYLE)
