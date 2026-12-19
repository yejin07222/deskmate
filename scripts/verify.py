"""데모 모드로 DeskMate를 띄워 주요 흐름을 확인한다 (요구사항 44). 가짜 데이터만 쓴다."""
import re
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

TITLE = "가짜 확인용 과제"


def _check(ok, detail):
    if not ok:
        raise AssertionError(detail)


def run(demo, request) -> list[tuple]:
    """[(이름, 통과, 설명)]. 화면의 버튼과 같은 요청을 보내고 저장된 것을 확인한다."""
    from deskmate import labels, session

    store = demo.store
    results = []

    def post(path, **form):
        status, _ = request("POST", path, {"token": demo.app.token, **form})
        _check(status == 303, f"{path} 응답 {status}")

    def page(path="/"):
        status, text = request("GET", path, None)
        _check(status == 200, f"{path} 응답 {status}")
        return text

    def last_activity():
        now = demo.clock.now()
        return store.activity_between(now - timedelta(minutes=1), now)[-1]

    def open_suggestion(**wanted):
        found = [s for s in store.suggestions(unanswered=True)
                 if all(s[k] == v for k, v in wanted.items())]
        _check(found, f"제안이 없음: {wanted}")
        return found[-1]

    def todo():
        _check("데모 조작판" in page(), "첫 화면이 데모가 아님")
        post("/add", title=TITLE)
        number = next(t["id"] for t in store.tasks() if t["title"] == TITLE)
        post("/start", key=f"my:{number}")
        _check(session.current(store) == f"my:{number}", "시작한 일이 아님")
        _check(TITLE in page(), "화면에 할 일이 없음")

    def classification():
        post("/demo/scene", scene="task")
        post("/demo/run", minutes=10)
        found = last_activity()
        _check(found.category == "task", f"과제 장면의 분류: {found.category}")

    def resume():
        post("/demo/scene", scene="away")
        post("/demo/run", minutes=6)
        post("/demo/scene", scene="idle")
        post("/demo/run", minutes=2)
        row = open_suggestion(kind="resume")
        before = len(demo.opened)
        post("/react", id=row["id"], button="start")
        _check(len(demo.opened) > before, "닫힌 창을 열지 않음")

    def routine():
        found = next(r for r in store.routines() if r["kind"] == "program")
        post("/routine", id=found["id"], answer="yes")
        return found

    def suggestion():
        found = next(r for r in store.routines() if r["kind"] == "program")
        post("/demo/routine", id=found["id"])
        row = open_suggestion(target=f"routine:{found['id']}")
        _check(row["message"] in page(), "제안이 화면에 없음")
        before = len(demo.opened)
        post("/react", id=row["id"], button="start")
        _check(len(demo.opened) > before, "수락했는데 열지 않음")

    def ask():
        post("/demo/run", minutes=60)  # 앞의 알림이 시간당 상한에서 빠지게
        post("/demo/scene", scene="video")
        post("/demo/run", minutes=20)
        row = open_suggestion(kind="classify")
        post("/react", id=row["id"], button="yes")

    def decisions():
        _check(re.search("<h2>결정</h2>.*<td>", page("/decisions")), "결정 기록이 비어 있음")

    def label():
        # 데모 기록은 장면마다 같은 제목이라 최근 3일만으로는 200개를 못 뽑는다.
        # 이 단계에서만 제목이 다른 가짜 틱을 최근 2일에 더한다.
        from deskmate.models import Activity, Record

        now = demo.clock.now()
        times = [now - timedelta(days=1, hours=12, seconds=-17) + timedelta(minutes=3 * i) for i in range(300)]
        store.insert_records([Record(t, "vocab.exe", f"가짜 단어장 {i}", "active", "input")
                              for i, t in enumerate(times)])
        store.add_activities([Activity(t, "study", None, 7) for t in times])
        store.add_judgments([(t, "study", None, 7, False) for t in times])
        post("/label/sample")
        first = labels.items(store)[0]
        post("/label", ts=first["ts"], choice="rest")
        _check(labels.items(store)[0]["category"] == "rest", "정답이 저장되지 않음")

    def score():
        text = page("/demo/eval")
        _check(all(h in text for h in ("1 분류", "3 이어하기", "5 제안")), "평가 표가 없음")

    for name, step in (("할 일 추가와 시작", todo), ("분류", classification),
                       ("이어하기", resume), ("반복 일 답", routine),
                       ("제안과 반응", suggestion), ("되묻기", ask),
                       ("결정 기록", decisions), ("정답 붙이기", label), ("평가", score)):
        try:
            step()
            results.append((name, True, ""))
        except Exception as e:  # 한 단계가 실패해도 나머지를 본다
            results.append((name, False, f"{type(e).__name__}: {e}"))
    return results


def report(results) -> int:
    for name, ok, detail in results:
        print(f"{'통과' if ok else '실패'}  {name}  {detail}".rstrip())
    failed = sum(not ok for _, ok, _ in results)
    print(f"{len(results) - failed}개 통과, {failed}개 실패")
    return 1 if failed else 0


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _http(port):
    opener = urllib.request.build_opener(_NoRedirect, urllib.request.ProxyHandler({}))

    def request(method, path, form=None):
        data = urlencode(form or {}).encode() if method == "POST" else None
        target = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data, method=method)
        try:
            with opener.open(target, timeout=60) as response:
                return response.status, response.read().decode()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read().decode()
    return request


def main() -> int:
    from deskmate import demo as demo_module

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    with tempfile.TemporaryDirectory(prefix="deskmate-verify-") as folder:
        demo = demo_module.Demo(folder)
        server = demo_module.start(demo, 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            return report(run(demo, _http(server.server_port)))
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
            demo.close()


if __name__ == "__main__":
    sys.exit(main())
