"""요구사항 10, 11 — Canvas 클라이언트. 가짜 transport 만 쓴다."""
import http.client
import inspect
import io
import traceback
import urllib.error
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest

from conftest import T0
from lms_fakes import BASE, TOKEN, FakeCanvas, client, reply


def _paged(pages):
    """pages 를 순서대로 돌려주고, 마지막이 아니면 next 링크를 붙인다."""
    seen = []

    def transport(request):
        seen.append(request)
        n = len(seen)
        headers = {}
        if n < len(pages):
            headers["Link"] = (f'<{BASE}/api/v1/courses?page=1>; rel="first", '
                               f'<{BASE}/api/v1/courses?page={n + 1}&per_page=100>; rel="next"')
        return reply(pages[n - 1], headers=headers)

    return transport, seen


def test_reads_every_page():
    """10-B"""
    transport, seen = _paged([[{"id": 1}], [{"id": 2}], [{"id": 3}]])

    assert [c["id"] for c in client(transport).courses()] == [1, 2, 3]
    assert len(seen) == 3
    assert "page=3" in seen[-1].full_url


def test_request_paths_and_parameters():
    fake = FakeCanvas()
    api = client(fake)
    api.courses()
    api.assignments(1)
    api.announcements([1, 2], T0 - timedelta(days=180), T0)

    urls = [urlsplit(r.full_url) for r in fake.requests]
    assert [u.path for u in urls] == [
        "/api/v1/courses", "/api/v1/courses/1/assignments", "/api/v1/announcements"]
    courses, assignments, announcements = (parse_qs(u.query) for u in urls)
    assert courses["enrollment_state"] == ["active"]
    assert courses["include[]"] == ["term"]
    assert assignments["include[]"] == ["submission"]
    assert announcements["context_codes[]"] == ["course_1", "course_2"]
    assert announcements["start_date"][0].startswith("2026-06-")
    assert announcements["end_date"][0].startswith("2026-12-")
    for params in (courses, assignments, announcements):
        assert params["per_page"] == ["100"]
    for r in fake.requests:
        assert r.get_header("Authorization") == f"Bearer {TOKEN}"
        assert TOKEN not in r.full_url


def test_only_get_without_body():
    """11"""
    fake = FakeCanvas()
    api = client(fake)
    api.courses()
    api.assignments(1)
    api.announcements([1], T0, T0)

    assert fake.requests
    assert all(r.get_method() == "GET" and r.data is None for r in fake.requests)


def test_client_has_no_write_surface():
    """11: 공개 함수는 읽기 셋뿐이고 메서드와 본문을 고르는 인자가 없다."""
    from deskmate.canvas import CanvasClient

    public = {n for n, v in inspect.getmembers(CanvasClient, callable) if not n.startswith("_")}
    assert public == {"courses", "assignments", "announcements"}
    for name in public | {"__init__"}:
        params = set(inspect.signature(getattr(CanvasClient, name)).parameters)
        assert not params & {"method", "data", "body", "json"}, name


@pytest.mark.parametrize("base", ["http://canvas.example.com", "canvas.example.com",
                                  "ftp://canvas.example.com", ""])
def test_non_https_refused_before_request(base):
    """10-E"""
    from deskmate.canvas import CanvasError

    fake = FakeCanvas()
    with pytest.raises((CanvasError, ValueError)) as error:
        client(fake, base).courses()
    assert fake.requests == []
    assert TOKEN not in str(error.value)


@pytest.mark.parametrize("target", ["https://evil.example.net/api/v1/courses?page=2",
                                    "http://canvas.example.com/api/v1/courses?page=2"])
@pytest.mark.parametrize("how", ["next", "redirect"])
def test_token_not_sent_elsewhere(how, target):
    """10-E: 다른 호스트나 http 로 가는 next 링크와 리다이렉트."""
    from deskmate.canvas import CanvasError

    seen = []

    def transport(request):
        seen.append(request)
        if len(seen) > 1:
            return reply([])
        if how == "next":
            return reply([], headers={"Link": f'<{target}>; rel="next"'})
        return reply([], status=302, headers={"Location": target})

    try:
        client(transport).courses()
    except CanvasError:
        pass
    assert seen[0].full_url.startswith(BASE)
    for request in seen[1:]:
        assert request.get_header("Authorization") is None


def _unauthorized(request):
    return reply({"errors": [{"message": f"Invalid token {TOKEN}"}]}, status=401)


def _http_error(request):
    raise urllib.error.HTTPError(request.full_url, 401, f"bad {TOKEN}",
                                 {"Authorization": f"Bearer {TOKEN}"}, None)


def _network_error(request):
    raise urllib.error.URLError(f"unreachable Bearer {TOKEN}")


@pytest.mark.parametrize("transport", [_unauthorized, _http_error, _network_error])
def test_errors_hide_token(transport, capsys):
    """10-D: 예외 문구와 연결된 원인까지 토큰이 없다."""
    from deskmate.canvas import CanvasError

    with pytest.raises(CanvasError) as error:
        client(transport).courses()

    text = "".join(traceback.format_exception(error.value)) + repr(error.value)
    out = capsys.readouterr()
    assert TOKEN not in text + out.out + out.err


@pytest.fixture
def wire(monkeypatch):
    """소켓 자리에 가짜를 끼워, 연결 없이 302 응답을 돌려준다. 보낸 바이트를 모은다."""
    sent = []

    class FakeSocket:
        def sendall(self, data):
            sent.append(bytes(data))

        def makefile(self, *args, **kwargs):
            # 첫 요청만 302. 따라가면 두 번째 요청이 200 을 받고 sent 에 남는다.
            if len(sent) == 1:
                head = ("302 Found\r\nLocation: "
                        "https://evil.example.net/api/v1/courses?page=2")
            else:
                head = "200 OK"
            return io.BytesIO(f"HTTP/1.1 {head}\r\nContent-Length: 2\r\n\r\n[]".encode())

        def settimeout(self, value):
            pass

        def close(self):
            pass

    def connect(self):
        self.sock = FakeSocket()

    monkeypatch.setattr(http.client.HTTPConnection, "connect", connect)
    monkeypatch.setattr(http.client.HTTPSConnection, "connect", connect)
    return sent


def test_default_transport_does_not_follow_redirects(wire):
    """10-I"""
    import urllib.request

    from deskmate.canvas import default_transport

    request = urllib.request.Request(f"{BASE}/api/v1/courses",
                                     headers={"Authorization": f"Bearer {TOKEN}"})
    status, headers, _ = default_transport(request)

    assert status == 302
    assert {k.lower(): v for k, v in headers.items()}["location"].startswith(
        "https://evil.example.net/")
    assert len(wire) == 1
    assert b"canvas.example.com" in wire[0]
