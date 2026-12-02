"""Canvas LMS 읽기 전용 클라이언트. GET 만 보낸다 (요구사항 11).

예외 문구에는 토큰이 섞이지 않도록 상태 코드, 예외 종류, 경로만 넣는다.
"""
import json
import re
import urllib.error
import urllib.request
from urllib.parse import urlencode, urlsplit

TIMEOUT_SEC = 30
NEXT_LINK = re.compile(r'<([^>]*)>\s*;\s*rel="next"')


class CanvasError(Exception):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def default_transport(request):
    """(상태 코드, 응답 헤더, 본문). 리다이렉트는 따라가지 않는다."""
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=TIMEOUT_SEC) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as e:
        with e:
            return e.code, dict(e.headers), e.read()


class CanvasClient:
    def __init__(self, base_url, token, transport=None):
        parts = urlsplit(base_url)
        if parts.scheme != "https" or not parts.netloc:
            raise CanvasError("lms_url 은 https:// 로 시작하는 주소여야 함")
        self._base = base_url.rstrip("/")
        self._host = parts.netloc.lower()
        self._token = token
        self._transport = transport

    def courses(self) -> list[dict]:
        return self._get_all("/api/v1/courses", [("enrollment_state", "active"),
                                                 ("include[]", "term")])

    def assignments(self, course_id) -> list[dict]:
        return self._get_all(f"/api/v1/courses/{int(course_id)}/assignments",
                             [("include[]", "submission")])

    def announcements(self, course_ids, start, end) -> list[dict]:
        params = [("context_codes[]", f"course_{int(i)}") for i in course_ids]
        params += [("start_date", start.isoformat()), ("end_date", end.isoformat())]
        return self._get_all("/api/v1/announcements", params)

    def _get_all(self, path, params) -> list[dict]:
        url = f"{self._base}{path}?{urlencode(params + [('per_page', 100)])}"
        items, seen = [], set()
        while url:
            parts = urlsplit(url)
            # 다른 곳을 가리키는 next 링크에는 토큰을 보내지 않는다.
            if parts.scheme != "https" or parts.netloc.lower() != self._host:
                raise CanvasError(f"다음 페이지 주소가 LMS 밖을 가리킴: {path}")
            if url in seen:
                raise CanvasError(f"다음 페이지 주소가 반복됨: {path}")
            seen.add(url)
            page, url = self._get(url, path)
            items += page
        return items

    def _get(self, url, path):
        """한 페이지의 (항목 목록, 다음 페이지 주소)."""
        transport = self._transport or default_transport
        try:
            request = urllib.request.Request(
                url, headers={"Authorization": f"Bearer {self._token}"}, method="GET")
            status, headers, body = transport(request)
        except Exception as e:
            raise CanvasError(f"LMS 연결 실패 ({type(e).__name__}): {path}") from None
        if status != 200:
            raise CanvasError(f"LMS 요청 실패 (HTTP {status}): {path}")
        try:
            page = json.loads(body)
        except ValueError:
            page = None
        if not isinstance(page, list):
            raise CanvasError(f"LMS 응답 형식이 잘못됨: {path}")
        link = next((v for k, v in headers.items() if k.lower() == "link"), "")
        found = NEXT_LINK.search(link)
        return page, found.group(1) if found else None
