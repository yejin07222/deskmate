"""합격 기준 1~5 를 한 번에 계산한다 (요구사항 43).

1 분류, 2 작업 환경, 3 이어하기, 4 반복 일, 5 제안. 출력에는 창 제목과 할 일 이름을 넣지 않는다.
"""
import dataclasses
from pathlib import Path

from . import intervention_metrics, labels, launch_metrics, llm as llm_module, rejudge
from .classify import REST, STUDY, TASK
from .judge import Judge
from .sanitize import blocked
from .store import from_text, to_text

MIN_ACCURACY = 0.7
MIN_RESUMES, MIN_USED = 10, 0.8
MIN_YES = 0.7
MAX_FAILURES = 3
DOCUMENT_PROGRAMS = {
    "winword.exe", "hwp.exe", "powerpnt.exe", "excel.exe", "onenote.exe", "acrord32.exe",
    "acrobat.exe", "code.exe", "devenv.exe", "pycharm64.exe", "idea64.exe"}


# ---- 1 분류 ----

def _predicted(category, todo_key) -> tuple:
    return category, todo_key if category == TASK else None


def _score(pairs) -> dict:
    """pairs: (맞았는지, 가중치)."""
    total = sum(w for _, w in pairs)
    return {"accuracy": sum(ok for ok, _ in pairs) / len(pairs) if pairs else None,
            "weighted": sum(w for ok, w in pairs if ok) / total if total else None}


def _labeled(store, found=None) -> list[tuple]:
    """(정답 항목, 그 틱의 기록과 분류)."""
    judged = {r["ts"]: r for r in store.judged_all()}
    return [(item, judged[item["ts"]]) for item in (labels.items(store) if found is None else found)
            if item["category"] not in (None, labels.SKIP) and item["ts"] in judged]


def _program_list(cfg, row) -> tuple:
    if row["presence"] == "away":
        return "away", None
    programs = DOCUMENT_PROGRAMS | {p.lower() for p in cfg.study_programs}
    return (STUDY if row["app"].lower() in programs else REST), None


def _classification(store, cfg, found=None) -> dict:
    items = _labeled(store, found)
    again = {item["ts"]: rejudge.predict(store, cfg, row) for item, row in items}
    wrong = {}

    def compare(name, predict):
        """정답→판단 방향별 틀린 개수."""
        counts = wrong[name] = {}
        for item, row in items:
            truth, got = (item["category"], item["todo_key"]), predict(row)
            if got != truth:
                there = _CATEGORY_NAMES.get(got[0], "없음")
                if got[0] == truth[0] == TASK:
                    there = "다른 할 일"
                key = f"{_CATEGORY_NAMES[truth[0]]}→{there}"
                counts[key] = counts.get(key, 0) + 1

    def score(predict):
        return _score([(predict(row) == (item["category"], item["todo_key"]), item["weight"])
                       for item, row in items])

    def rules(row):
        return _predicted(row["rules_category"], row["rules_todo_key"])

    answers = {}
    for row in store.eval_answers():
        answers.setdefault(row["model"], {})[row["ts"]] = row
    models = {}
    for model, found in sorted(answers.items()):
        def predict(row, found=found):
            answer = found.get(row["ts"]) if row["vague"] else None
            if answer is None or answer["category"] is None:
                return rules(row)
            return _predicted(answer["category"], answer["todo_key"])

        models[model] = {**score(predict),
                         "missing": sum(bool(r["vague"]) and r["ts"] not in found
                                        for _, r in items)}
    final = score(lambda r: _predicted(r["category"], r["todo_key"]))
    ruled = score(rules)
    compare("rules", rules)
    compare("final", lambda r: _predicted(r["category"], r["todo_key"]))
    compare("programs", lambda r: _program_list(cfg, r))
    rejudged = {}
    for name in ("rules", "final"):
        def predict(row, name=name):
            return again[row["ts"]][name]

        rejudged[name] = score(predict)
        compare(f"rejudged_{name}", predict)
    enough = len(items) >= labels.SIZE
    return {"labeled": len(items), "enough": enough,
            "passed": enough and final["accuracy"] >= MIN_ACCURACY
            and final["accuracy"] > ruled["accuracy"],
            "rules": ruled, "final": final,
            "programs": score(lambda r: _program_list(cfg, r)), "models": models,
            "rejudged": rejudged, "wrong": wrong}


# ---- 2 작업 환경, 3 이어하기 ----

def _finished(store, row, now) -> bool:
    began = from_text(row["ts"])
    end = began + launch_metrics.WINDOW
    return end <= now and not any(
        e.kind in ("pause", "stop") for e in store.events_between(began, end))


def _environment(store, now) -> dict:
    automatic = {s["launch_id"] for s in store.suggestions() if s["action"] == "open"}
    found = [launch_metrics.measure(store, r["id"]) for r in store.launches()
             if r["source"] not in ("resume", "mcp", "plan") and r["id"] not in automatic
             and _finished(store, r, now)]
    totals = {"missed": "added", "unneeded": "ours_unneeded", "closed_fast": "closed_fast",
              "redo_missed": "redo_missed", "redo_unneeded": "redo_unneeded"}
    return {"launches": len(found),
            **{name: sum(len(getattr(m, field)) for m in found)
               for name, field in totals.items()}}


def _resume(store, now) -> dict:
    count = opened = used = 0
    for row in store.launches():
        if row["source"] != "resume" or not _finished(store, row, now):
            continue
        items = {(i["kind"], i["item"]) for i in store.launch_items(row["id"])
                 if i["set"] == "ours" and i["result"] == "ok" and i["kind"] != "url"}
        if not items:
            continue
        count += 1
        opened += len(items)
        used += len(items & launch_metrics.fronted(store, row["id"]))
    ratio = used / opened if opened else None
    enough = count >= MIN_RESUMES
    return {"count": count, "opened": opened, "used": used, "ratio": ratio,
            "enough": enough, "passed": enough and ratio >= MIN_USED}


# ---- 4 반복 일, 5 제안 ----

def _routine(store) -> dict:
    got = intervention_metrics.routine_accuracy(store)
    return {**got, "passed": got["enough"] and got["ratio"] >= MIN_YES}


def report(store, cfg, now) -> dict:
    kept = store.tune_labels()
    return {"tune": _classification(store, cfg, kept) if kept else None,
            "classification": _classification(store, cfg),
            "sample": labels.summary(store),
            "environment": _environment(store, now),
            "resume": _resume(store, now),
            "routine": _routine(store),
            "suggestion": intervention_metrics.suggestion_outcomes(store),
            "review": intervention_metrics.review_outcomes(store, cfg.interval_sec)}


# ---- 모델별 ----

def run_models(store, cfg, clock, models, allow_api=False, key=None, sdk=None,
               transport=None) -> dict:
    """정답이 붙은 애매한 틱을 모델마다 다시 묻고 답을 저장한다. 실패는 저장하지 않는다."""
    api = [m for m in models if m.startswith("claude")]
    if api and not (allow_api and key):
        raise ValueError(f"{', '.join(api)}: --allow-api 와 .env 의 ANTHROPIC_API_KEY 가 필요해요.")
    done = {(r["ts"], r["model"]) for r in store.eval_answers()}
    ticks = [row for _, row in _labeled(store) if row["vague"]]
    judge = Judge(store, cfg)
    result = {}
    for model in models:
        own = dataclasses.replace(
            cfg, llm_model=model, llm_daily_limit=10 ** 9,
            llm_provider=llm_module.ANTHROPIC if model in api else llm_module.OLLAMA)
        count = result[model] = {"asked": 0, "failed": 0}
        streak = 0
        for row in ticks:
            if streak >= MAX_FAILURES:
                break
            if (row["ts"], model) in done:
                continue
            ts = from_text(row["ts"])
            record = store.records_between(ts, ts)[0]
            if blocked(cfg, record.app, record.title):
                store.add_eval_answer(row["ts"], model, None, None)
                continue
            payload, schema, ids = judge.request(record, labels.todos_at(store, ts), ts)
            # 실패 뒤 대기가 다음 틱에 넘어가지 않게 틱마다 새로 만든다.
            asker = llm_module.LLM(store, own, clock, key=key, sdk=sdk, transport=transport)
            answer = asker.ask("eval", payload, schema)
            if answer is None:
                count["failed"] += 1
                streak += 1
                continue
            count["asked"] += 1
            streak = 0
            choice = None if answer["confidence"] == "low" else answer["choice"]
            if choice in ids:
                store.add_eval_answer(row["ts"], model, TASK, ids[choice])
            else:
                store.add_eval_answer(
                    row["ts"], model, choice if choice in (STUDY, REST) else None, None)
    return result


# ---- 출력 ----

def _percent(value) -> str:
    return "-" if value is None else f"{value:.1%}"


def _verdict(part) -> str:
    if not part["enough"]:
        return "아직 판단하기 이름"
    return "합격" if part["passed"] else "불합격"


def _table(head, rows) -> list[str]:
    return ["| " + " | ".join(map(str, row)) + " |"
            for row in (head, ["---"] * len(head), *rows)]


_CATEGORY_NAMES = {"study": "공부", "rest": "휴식", "away": "자리 비움", "task": "할 일"}


def _sample_lines(sample) -> list[str]:
    """정답 붙이기 표본을 뽑은 방법과 칸별 개수. 창 제목과 할 일 이름은 없다."""
    if not sample:
        return []
    if sample["period"] and sample.get("test"):
        since, until = sample["period"]
        lines = [f"표본 기간: {since:%Y-%m-%d %H:%M} ~ {until:%Y-%m-%d %H:%M} (시험용)",
                 f"뽑는 방법: 6시간대 × 최종 분류 칸에 고르게, 칸 안에서는 날짜를 돌아가며 무작위"
                 f"(시드 {sample['seed']}), 같은 창은 {sample['apart_min']}분 이상 떨어져야 다시 뽑음. "
                 "기록 제외 틱, DeskMate 자기 창 틱, 고치기용에 쓴 틱은 뺌. 빈 칸은 다른 칸에서 채움."]
    elif sample["period"]:
        since, until = sample["period"]
        lines = [f"표본 기간: {since:%Y-%m-%d %H:%M} ~ {until:%Y-%m-%d %H:%M} "
                 f"(만든 날 포함 최근 {sample['days']}일)",
                 f"뽑는 방법: 6시간대 × 최종 분류 칸에 고르게, 칸 안에서는 날짜를 돌아가며 무작위"
                 f"(시드 {sample['seed']}), 같은 창은 {sample['apart_min']}분 이상 떨어져야 다시 뽑음. "
                 "기록 제외 틱과 DeskMate 자기 창 틱은 뺌. 빈 칸은 다른 칸에서 채움."]
    else:
        lines = ["표본 기간: 기록 없음 (예전 방식 표본)"]
    lines += [f"모름 {sample['skipped']}개 (정답에서 빼고 같은 기간에서 새로 뽑아 채움)", "", "칸별 개수", ""]
    rows = []
    for cell, got in sample["cells"].items():
        hour, _, category = cell.partition("/")
        name = f"{int(hour) * 6}~{int(hour) * 6 + 6}시 / {_CATEGORY_NAMES.get(category, category)}"
        rows.append((name, got["sampled"], got["labeled"], got["skipped"]))
    return lines + _table(("칸(시간대 / 그때 분류)", "뽑힘", "정답", "모름"), rows)


def _compare_lines(c, tune) -> list[str]:
    """시험용 표본: 기록 당시와 고친 규칙, 틀린 방향, 고치기용 한 줄."""
    if not tune:
        return []

    def methods(part):
        return (("규칙만 (기록 당시)", part["rules"], "rules"),
                ("DeskMate (기록 당시)", part["final"], "final"),
                ("규칙만 (고친 규칙)", part["rejudged"]["rules"], "rejudged_rules"),
                ("DeskMate (고친 규칙)", part["rejudged"]["final"], "rejudged_final"),
                ("프로그램 이름만", part["programs"], "programs"))

    def directions(counts):
        return ", ".join(f"{k} {n}" for k, n in sorted(counts.items(), key=lambda x: -x[1])) or "-"

    rows = [(name, _percent(got["accuracy"]), _percent(got["weighted"]),
             directions(c["wrong"][key])) for name, got, key in methods(c)]
    one = ", ".join(f"{name} {_percent(got['accuracy'])}" for name, got, _ in methods(tune))
    return ["", "판단 비교 (합격 여부는 기록 당시 판단으로 봄)", "",
            *_table(("방법", "표본 정확도", "시간 비율 가중", "틀린 방향 (정답→판단)"), rows),
            "", f"고치기용 {tune['labeled']}개(이 표본을 보고 규칙을 고침): {one}"]


def render(report) -> str:
    c, e = report["classification"], report["environment"]
    r, y, s, v = (report[k] for k in ("resume", "routine", "suggestion", "review"))
    methods = [("규칙만", c["rules"], "-")]
    methods += [(f"LLM {name}", got, got["missing"]) for name, got in c["models"].items()]
    methods += [("최종", c["final"], "-"), ("프로그램 이름 고정 목록", c["programs"], "-")]
    lines = [f"## 1 분류: {_verdict(c)}",
             f"정답 {c['labeled']}개 (200개 필요). 70% 이상이고 규칙만보다 높아야 합격.", ""]
    lines += _table(("방법", "표본 정확도", "시간 비율 가중", "답 없는 틱"),
                    [(name, _percent(got["accuracy"]), _percent(got["weighted"]), missing)
                     for name, got, missing in methods])
    lines += _compare_lines(c, report.get("tune"))
    lines += ["", *_sample_lines(report.get("sample"))]
    lines += ["", "## 2 작업 환경: 비교", f"\"시작\" {e['launches']}번의 합.", ""]
    lines += _table(("방식", "빠뜨린 창", "필요 없던 창", "1분 안에 닫음"), [
        ("DeskMate", e["missed"], e["unneeded"], e["closed_fast"]),
        ("지난번 창 전부", e["redo_missed"], e["redo_unneeded"], "-")])
    lines += ["", f"## 3 이어하기: {_verdict(r)}",
              "10번 이상에서 다시 연 창의 80% 이상을 10분 안에 다시 써야 합격.", ""]
    lines += _table(("이어하기", "연 창", "다시 쓴 창", "비율"),
                    [(r["count"], r["opened"], r["used"], _percent(r["ratio"]))])
    lines += ["", f"## 4 반복 일: {_verdict(y)}",
              "후보 5개 이상에서 \"맞다\"가 70% 이상이어야 합격.", ""]
    lines += _table(("답한 후보", "맞다", "비율"),
                    [(y["answered"], y["yes"], _percent(y["ratio"]))])
    lines += ["", f"## 5 제안: {_verdict(s)}",
              "20번 이상에서 수락이 절반 이상이고, 뒤 10번의 무시와 거절 비율이 앞 10번보다 낮아야 합격.", ""]
    lines += _table(("전체", "수락", "미루기", "무시", "거절", "앞 10번 무시와 거절", "뒤 10번",
                     "수락 후 취소(뺌)"), [
        (s["total"], s["accept"], s["later"], s["ignore"], s["refuse"],
         _percent(s["first10"]), _percent(s["last10"]), s["cancelled"])])
    lines += ["", "개입 검토(참고)", ""]
    lines += _table(("구분", "수", "15분 안에 그 일을 함"), [
        ("막음", v["blocked"], _percent(v["blocked_done"])),
        ("보냄", v["sent"], _percent(v["sent_done"]))])
    return "\n".join(lines) + "\n"


def save(report, data_dir, now) -> Path:
    path = Path(data_dir) / "eval" / f"{now:%Y%m%d-%H%M%S}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(render(report).encode("utf-8"))
    return path
