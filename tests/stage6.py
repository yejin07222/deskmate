"""6단계 테스트 도구. 가짜 LLM 응답, 키, 과목, 단어만 쓴다. 실제 Ollama 와 API 는 부르지 않는다.

테스트가 정하는 약속 (구현은 여기에 맞춘다):

설정과 키
- Config.llm_daily_limit = 100, ask_daily_limit = 5
- Config.llm_provider = "ollama" | "anthropic", llm_model = "" (제공자 기본값),
  ollama_url = "http://127.0.0.1:11434" (127.0.0.1 만)
- envfile.load_token(path, "ANTHROPIC_API_KEY") (이름을 안 주면 CANVAS_TOKEN)

sanitize (순수)
- mask(text) -> 가리고 80자로 자른 문자열

llm
- LLM(store, cfg, clock, key=None, sdk=None, transport=None). cfg.llm_provider 로 고른다.
- transport(urllib.request.Request, timeout) -> (상태 코드, 헤더 dict, 본문 bytes). Ollama 용.
  리다이렉트를 따라가지 않고 3xx 를 그대로 돌려준다. 키는 필요 없다.
- sdk 는 anthropic 모듈 모양 (sdk.Anthropic(...).messages.create(...)).
  없으면 늦게 import 한다. 키가 있어야 한다.
- ask(purpose, payload: dict, schema: dict) -> dict | None. purpose "classify"|"review"|"message"

LLM 답의 모양
- 분류 {"choice": "T1"|"study"|"rest"|"unknown", "confidence": "high"|"medium"|"low",
  "reason"}. "low" 는 "unknown" 과 같다.
- 개입 {"send": bool, "reason", "message"}, 위험 알림 {"message"}

judge
- Judge(store, cfg, llm=None, run=None). run(work) 은 LLM 호출을 돌리는 함수
  (기본은 워커 스레드, 테스트는 그 자리에서 부른다)
- Recorder(..., judge=Judge), Coach(..., judge=Judge, llm=LLM). 넘긴 것은 recorder.judge, coach.llm

companion
- companions(ts, app, reason) 의 reason 은 "sound" | "switch"

되묻기
- suggestions.kind="classify". coach.react(..., 버튼, ..., choice=None)
  버튼 "yes"(accept) | "no"(refuse) | "other"(correct, choice="study"|"rest"|할 일 key)
- web POST /react (token, id, button, choice)

intervention_metrics
- review_outcomes(store) -> {"blocked", "sent", "blocked_done", "sent_done"} (done 은 비율)
"""
import json
from types import SimpleNamespace

from conftest import run_ticks
from stage3 import front

KEY = "FAKE-LLM-KEY-0000-ZXCV"
APP = "fakeapp.exe"
VAGUE = "가짜 영상 모음"     # 규칙 8 ("휴식" 추측)
LECTURE = "가짜 강의 자료"   # 규칙 7 ("공부" 추측)


def give_clue(store, clock, *titles):
    """그 창 제목에 할 일과 이어지는 단서를 준다 (PLAN.md ⑱): 같은 제목 탭의 주소에 과목 이름.
    분류 규칙의 결과는 바꾸지 않는다 (제목과 프로그램은 그대로)."""
    for title in titles:
        store.see_web_tab("clue:none", "clue.exe", title, "front", clock.now(), 10)
    for tab in store.web_tabs("clue:none"):
        store.set_web_tab_url(tab["id"], "https://example.com/가짜과목A/week3")


def now_run(work):
    work()


def choice(value="unknown", reason="가짜 이유", confidence="high"):
    return {"choice": value, "confidence": confidence, "reason": reason}


def verdict(send=True, reason="가짜 이유", message="{todo} 지금 해볼까요?"):
    return {"send": send, "reason": reason, "message": message}


class FakeSDK:
    """anthropic 모듈이면서 Ollama transport. answer 는 dict, 본문 문자열, 예외, 또는
    (요청 글, 스키마) -> 그중 하나. stop_reason "end_turn" 은 Ollama 에서 done_reason "stop".
    """

    def __init__(self, answer=None, stop_reason="end_turn", status=200):
        self.status = status
        self.answer = choice() if answer is None else answer
        self.stop_reason = stop_reason
        self.clients = []   # 생성 인자
        self.requests = []  # SDK: messages.create 인자. Ollama: url, method, headers, timeout, body

    def Anthropic(self, **kwargs):
        self.clients.append(kwargs)
        return SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _answer(self, request):
        self.requests.append(request)
        answer = self.answer
        if callable(answer) and not isinstance(answer, BaseException):
            answer = answer(sent_text(request), schema_of(request))
        if isinstance(answer, BaseException):
            raise answer
        return answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)

    def _create(self, **kwargs):
        text = self._answer(kwargs)
        return SimpleNamespace(stop_reason=self.stop_reason,
                               content=[SimpleNamespace(type="text", text=text)])

    def __call__(self, request, timeout):
        text = self._answer({"url": request.full_url, "method": request.get_method(),
                             "headers": dict(request.header_items()), "timeout": timeout,
                             "body": json.loads(request.data)})
        done = "stop" if self.stop_reason == "end_turn" else self.stop_reason
        body = {"message": {"role": "assistant", "content": text},
                "done": True, "done_reason": done}
        return self.status, {}, json.dumps(body).encode()

    @property
    def sent(self):
        """지금까지 보낸 모든 내용."""
        return "\n".join(map(sent_text, self.requests))


def schema_of(request):
    if "body" in request:
        return request["body"]["format"]
    return request["output_config"]["format"]["schema"]


def sent_text(request):
    return json.dumps(request, ensure_ascii=False, default=str)


def make_llm(store, cfg, clock, sdk, key=KEY):
    from deskmate.llm import LLM

    return LLM(store, cfg, clock, key=key, sdk=sdk, transport=sdk)


def make_judge(store, cfg, clock, sdk=None):
    from deskmate.judge import Judge

    llm = None if sdk is None else make_llm(store, cfg, clock, sdk)
    return Judge(store, cfg, llm=llm, run=now_run)


def make_recorder(cfg, store, probe, clock, sdk=None, **extra):
    from deskmate.recorder import Recorder

    return Recorder(cfg, store, probe, clock, judge=make_judge(store, cfg, clock, sdk), **extra)


def watch(recorder, probe, clock, title, seconds, app=APP):
    front(probe, app, title)
    run_ticks(recorder, clock, seconds // 5)


def results(store, clock, title):
    """그 제목 틱들의 (분류, 할 일 key) 집합."""
    start, end = clock.now().replace(hour=0), clock.now()
    times = {r.ts for r in store.records_between(start, end) if r.title == title}
    return {(a.category, a.todo_key) for a in store.activity_between(start, end) if a.ts in times}
