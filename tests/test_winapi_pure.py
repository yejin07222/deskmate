"""요구사항 8 — 단축키 문자열 파싱."""
import pytest

MOD_ALT, MOD_CONTROL, MOD_SHIFT = 0x1, 0x2, 0x4


def test_parse_hotkey():
    from deskmate.winapi import parse_hotkey

    modifiers, vk = parse_hotkey("ctrl+alt+shift+p")
    assert modifiers & 0xF == MOD_ALT | MOD_CONTROL | MOD_SHIFT  # MOD_NOREPEAT 는 무시
    assert vk == ord("P")


def test_parse_hotkey_rejects_garbage():
    from deskmate.winapi import parse_hotkey

    with pytest.raises(ValueError):
        parse_hotkey("ctrl+없는키")
