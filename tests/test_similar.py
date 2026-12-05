"""비슷한 이름 이어서 학습 (PLAN.md). 가짜 데이터만.

약속: similar.stem(이름). POST /start 가 질문 화면(200)을 돌려주고, 답은 /start 에 similar=yes|no.
"""
import pytest

from lms_fakes import seed_assignment, seed_course
from stage3 import add_todo, started
from test_edit import app, request  # noqa: F401  (app 은 fixture)


def press(app, key, **form):
    status, _, body = request(app, "POST", "/start", token=app.token, key=key, **form)
    return status, body.decode("utf-8")


def learn(store, key, name, clock):
    store.link_file(key, name, clock.now())


def files(store, key):
    from deskmate import environment

    return [name for name, _ in environment.build(store, key).files]


@pytest.mark.parametrize("name, expected", [
    ("커미션-가짜님", "커미션"), ("영어공부-day1", "영어공부"), ("Homework 12", "homework"),
    ("week14", "week"), ("CS101-과제", "cs101"), ("7", "")])
def test_stem(name, expected):
    from deskmate import similar

    assert similar.stem(name) == expected


def test_yes_inherits(app, store, clock):
    old = add_todo(store, "커미션-가짜갑")
    learn(store, old, "fake_old.psd", clock)
    new = add_todo(store, "커미션-가짜을")
    status, text = press(app, new)
    assert status == 200 and "비슷해 보여요" in text and "커미션-가짜갑" in text
    assert 'value="yes"' in text and 'value="no"' in text and started(store) is None
    assert press(app, new, similar="yes")[0] == 303
    assert started(store) == new and files(store, new) == ["fake_old.psd"]
    asked = store.similar_ask(new)
    assert (asked["source_key"], asked["answer"]) == (old, 1) and asked["answered_ts"]
    learn(store, old, "fake_later.psd", clock)
    learn(store, new, "fake_new.psd", clock)
    assert files(store, new) == ["fake_new.psd", "fake_old.psd"]


def test_no_is_not_asked_again(app, store, clock):
    learn(store, add_todo(store, "영어공부-day1"), "fake_en.pdf", clock)
    new = add_todo(store, "영어공부-day2")
    assert press(app, new)[0] == 200
    assert press(app, new)[0] == 200  # 답하지 않았으면 다시 묻는다
    assert press(app, new, similar="no")[0] == 303
    assert started(store) == new and files(store, new) == []
    assert press(app, new)[0] == 303 and store.similar_ask(new)["answer"] == 0


def test_not_asked_when_learned(app, store, clock):
    learn(store, add_todo(store, "week14"), "fake_14.pdf", clock)
    new = add_todo(store, "week15")
    learn(store, new, "fake_15.pdf", clock)
    assert press(app, new)[0] == 303 and store.similar_ask(new) is None


def test_lms_same_course_only(app, store, clock, data_dir):
    seed_course(data_dir, 1, "가짜 과목 하나")
    seed_course(data_dir, 2, "가짜 과목 둘")
    seed_assignment(data_dir, 11, course_id=1, name="Homework 12")
    seed_assignment(data_dir, 21, course_id=2, name="Homework 13")
    seed_assignment(data_dir, 12, course_id=1, name="Homework 14")
    learn(store, "lms:11", "fake_hw.py", clock)
    assert press(app, "lms:21")[0] == 303
    assert press(app, "lms:12")[0] == 200
