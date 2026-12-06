"""설정 화면 테스트 도우미 (PLAN.md ⑩). 눌러 보기는 폼을 읽어 그대로 보낸다."""
import re
from urllib.parse import urlencode


def get(app, route="/settings"):
    return app.handle("GET", route, {"Host": f"127.0.0.1:{app.cfg.web_port}"}, b"")[2].decode("utf-8")


def press(app, text, button_pattern):
    """button_pattern 이 든 <button> 의 폼을 그대로 보낸다. (상태 코드, 주소)."""
    for form in re.findall(r'<form method="post" action="([^"]+)">(.*?)</form>', text, re.S):
        action, inner = form
        if re.search(button_pattern, inner, re.S):
            fields = dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)">',
                                     inner))
            headers = {"Host": f"127.0.0.1:{app.cfg.web_port}"}
            status, reply, _ = app.handle("POST", action, headers, urlencode(fields).encode())
            return status
    raise AssertionError(f"눌러 볼 버튼이 없음: {button_pattern}")
