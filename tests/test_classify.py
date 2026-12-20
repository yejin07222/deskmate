"""요구사항 16 — 분류 규칙 (순수 함수).

classify(app, title, presence, todos, cfg, started=None, links=None)
  -> .category("task"|"study"|"rest"|"away"|None), .todo_key, .rule(표의 순서 번호)
links: {파일 이름: {todo key, ...}}
"""
import pytest

LONG, COMMON, SHORT, LONGER = "my:1", "my:2", "my:3", "my:4"


def _todos():
    from deskmate.todos import Todo

    def todo(key, title, course):
        return Todo(key, title, None, course, "task", False)

    return [todo(LONG, "가짜 보고서 작성", "가짜과목A"),
            todo(COMMON, "과제1", "가짜과목B"),
            todo(SHORT, "퀴즈", "가짜과목A"),
            todo(LONGER, "가짜 보고서 작성 발표자료", "가짜과목C")]


def _classify(cfg, title, presence="active", app="chrome.exe", **kw):
    from deskmate.classify import classify

    return classify(app, title, presence, _todos(), cfg, **kw)


LINKS = {"data.xlsx": {LONG}, "shared.docx": {LONG, COMMON}}

TABLE = [
    # 제목, presence, 시작한 일, 분류, 할 일, 규칙
    ("", "excluded", LONG, None, None, 1),
    ("가짜 보고서 작성", "away", LONG, "away", None, 2),
    ("가짜 보고서 작성 - Word", "active", None, "task", LONG, 3),
    ("가짜-보고서_작성.docx", "active", None, "task", LONG, 3),
    ("가짜과목B 과제1 - Word", "active", None, "task", COMMON, 3),
    ("가짜과목A 퀴즈", "active", None, "task", SHORT, 3),
    ("가짜 보고서 작성 발표자료", "active", None, "task", LONGER, 3),
    ("가짜과목A 가짜 보고서 작성 발표자료", "active", None, "task", LONG, 3),
    ("가짜 보고서 작성 발표자료", "active", LONG, "task", LONG, 3),
    ("과제1 - Word", "active", None, "study", None, 7),
    ("퀴즈 모음", "active", None, "rest", None, 8),
    ("넷플릭스", "active", LONG, "rest", None, 4),
    ("검색 결과 - Chrome", "active", LONG, "task", LONG, 5),
    ("data.xlsx - Excel", "active", COMMON, "task", COMMON, 5),
    ("data.xlsx - Excel", "active", None, "task", LONG, 6),
    ("shared.docx - Word", "active", None, "study", None, 7),
    ("가짜과목A 공지", "active", None, "study", None, 7),
    ("아무 화면", "reading", None, "study", None, 7),
    ("chapter.pdf - Reader", "active", None, "study", None, 7),
    ("아무 영상", "active", None, "rest", None, 8),
]


@pytest.mark.parametrize("title, presence, current, category, key, rule", TABLE)
def test_table(cfg, title, presence, current, category, key, rule):
    """16-A"""
    result = _classify(cfg, title, presence, started=current, links=LINKS)
    assert (result.category, result.todo_key, result.rule) == (category, key, rule)


WORK = [("winword.exe", "report.docx - Word"), ("chrome.exe", "검색 결과 - Chrome"),
        ("chrome.exe", "제목 없는 문서 - Google Docs"), ("code.exe", "main.py - Visual Studio Code")]


@pytest.mark.parametrize("app, title", WORK)
def test_after_start_everything_is_the_task(cfg, app, title):
    """16-D"""
    result = _classify(cfg, title, app=app, started=LONG)
    assert (result.category, result.todo_key) == ("task", LONG)


@pytest.mark.parametrize("app, title, category", [
    (*WORK[0], "study"), (*WORK[1], "rest"), (*WORK[2], "rest"), (*WORK[3], "study")])
def test_without_start_current_rules(cfg, app, title, category):
    """16-D"""
    result = _classify(cfg, title, app=app)
    assert (result.category, result.todo_key) == (category, None)


@pytest.mark.parametrize("app, title", [
    ("chrome.exe", "넷플릭스"), ("chrome.exe", "Netflix - Chrome"),
    ("leagueclient.exe", ""), ("league of legends.exe", "게임")])
def test_rest_words(cfg, app, title):
    """16-I"""
    result = _classify(cfg, title, app=app, started=LONG)
    assert (result.category, result.rule) == ("rest", 4)


def test_rest_words_match_whole_word_and_lose_to_todo_name(cfg):
    """16-I"""
    assert _classify(cfg, "netflixclone", started=LONG).todo_key == LONG
    assert _classify(cfg, "가짜 보고서 작성 - Netflix", started=LONG).rule == 3


@pytest.mark.parametrize("title", ["Netflix - Chrome", "netflix 강의"])
def test_rest_words_ignored_without_start(data_dir, title):
    """16-I"""
    from conftest import make_config

    with_words = _classify(make_config(data_dir, rest_words=("netflix",)), title)
    without = _classify(make_config(data_dir, rest_words=()), title)
    assert with_words == without
