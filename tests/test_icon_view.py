"""아이콘 보기 (PLAN.md ④-1). 가짜 그림만.

약속: POST /view (view=list|icon). 칸은 <li class="cell ...">. 올리기는 multipart/form-data 로
POST /icon (token, key, file, original=1 선택), POST /icon/reset (token, key).
파일은 data/icons/todo-<출처>-<번호>.png, 화면의 그림 주소는 /icon/<key>.
"""
import io
import re

import pytest
from PIL import Image

from stage3 import add_todo, started
from test_edit import app, page, post, request  # noqa: F401  (app 은 fixture)


def picture(size=(100, 60), fmt="PNG", color=(200, 30, 30)):
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, fmt)
    return out.getvalue()


def upload(app, route, data, **fields):
    fields = {"token": app.token, **fields}
    parts = [f'--fake\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
             for k, v in fields.items()]
    parts.append(b'--fake\r\nContent-Disposition: form-data; name="file"; filename="a.png"\r\n'
                 b"Content-Type: image/png\r\n\r\n" + data + b"\r\n--fake--\r\n")
    headers = {"Host": f"127.0.0.1:{app.cfg.web_port}",
               "Content-Type": "multipart/form-data; boundary=fake"}
    return app.handle("POST", route, headers, b"".join(parts))[0]


def icon_file(data_dir, key):
    return data_dir / "icons" / f"todo-{key.replace(':', '-')}.png"


def test_view_is_kept(app, store, clock):
    key = add_todo(store, "가짜 <아이콘> 일")
    assert 'class="cell' not in page(app)
    assert post(app, "/view", view="icon") == 303
    for _ in range(2):
        text = page(app)
        cell = re.search(r'<li class="cell.*?</li>', text, re.S)[0]
        assert "&lt;아이콘&gt;" in cell and f'src="/icon/{key}' in cell
        assert 'action="/start"' in cell and f'value="{key}"' in cell
        assert [g for g in re.findall(r'data-group="(\w+)"', text)] == ["today", "week", "long"]
        assert 'action="/icon/pick"' in text and 'type="file"' not in text  # PLAN.md ⑩-10
    assert post(app, "/start", key=key) == 303 and started(store) == key
    assert "하는 중" in re.search(r'<li class="cell.*?</li>', page(app), re.S)[0]
    assert post(app, "/view", view="list") == 303 and 'class="cell' not in page(app)
    assert post(app, "/view", view="x") == 400


def test_default_icon(app, store):
    key = add_todo(store)
    status, headers, body = request(app, "GET", f"/icon/{key}")
    assert status == 200 and headers["Content-Type"] == "image/png"
    assert Image.open(io.BytesIO(body)).size == (32, 32)
    assert request(app, "GET", "/icon/..%2F..%2Fx")[0] == 404


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
@pytest.mark.parametrize("extra, size", [({}, (32, 32)), ({"original": "1"}, (60, 60))])
def test_upload_and_reset(app, store, data_dir, fmt, extra, size):
    key = add_todo(store)
    assert upload(app, "/icon", picture(fmt=fmt), key=key, **extra) == 303
    with Image.open(icon_file(data_dir, key)) as saved:  # 열어 두면 윈도우에서 못 지운다
        assert saved.format == "PNG" and saved.size == size
    assert request(app, "GET", f"/icon/{key}")[2] == icon_file(data_dir, key).read_bytes()
    assert post(app, "/icon/reset", key=key) == 303 and not icon_file(data_dir, key).exists()


@pytest.mark.parametrize("data", [b"not a picture", picture(fmt="GIF"),
                                  picture() + b"0" * (5 * 1024 * 1024)])
def test_refused(app, store, data_dir, data):
    key = add_todo(store)
    assert upload(app, "/icon", data, key=key) in (400, 413)
    assert not icon_file(data_dir, key).exists()


def test_token_and_key(app, store, data_dir):
    key = add_todo(store)
    assert upload(app, "/icon", picture(), key=key, token="x") == 403
    assert upload(app, "/icon", picture(), key="my:999") == 404
    assert not (data_dir / "icons").exists()


def test_removed_with_todo(app, store, data_dir):
    first, second = add_todo(store, "가짜 하나"), add_todo(store, "가짜 둘")
    for key in (first, second):
        assert upload(app, "/icon", picture(), key=key) == 303
    assert post(app, "/delete", key=first, confirm="1") == 303
    assert not icon_file(data_dir, first).exists() and icon_file(data_dir, second).exists()
    store.wipe_all()
    assert icon_file(data_dir, second).exists()
    store.wipe_all(include_todos=True)
    assert not icon_file(data_dir, second).exists()


def test_server_reads_large_upload():
    from deskmate import web

    assert web.body_limit("/icon") > 5 * 1024 * 1024
    assert web.body_limit("/start") == web.MAX_BODY
