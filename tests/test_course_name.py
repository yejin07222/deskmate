"""괄호 안이 영어뿐이면 뗀다 (PLAN.md 다). 가짜 이름만."""
import pytest

BASE = "가짜과목및연습"


@pytest.mark.parametrize("tail", [
    "(FAKE MATH AND PRACTICE)", "（FAKE MATH）", "(FAKE\xa0MATH AND PRACTICE)", "(FAKE’S MATH)",
    "(FAKE MATH Ⅱ)", "(FAKE – MATH)", "(FAKE MATH AND​ PRACTICE)", "(FAKE MATH 2)",
    "(FAKE(F) MATH)", "（FAKE MATH)", "(FAKE MATH/LAB; A+B)"])
def test_english_removed(tail):
    from deskmate.web import short_course

    assert short_course(BASE + tail) == BASE
    assert short_course(f"999R (가짜-학부){BASE}{tail}-00분반") == BASE


@pytest.mark.parametrize("name", [
    "가짜과목(II)", "가짜과목(Ⅱ)", "가짜과목(심화)", "가짜과목(FAKE 심화)", "가짜과목(2)",
    "(FAKE ONLY)"])
def test_kept(name):
    from deskmate.web import short_course

    assert short_course(name) == name
