"""작업 동반 표시 (요구사항 17). 분류와 별도이며 프로그램을 미리 정하지 않는다.

작업(할 일과 공부)이 이어질 때, 맨 앞이 아니면서 (a) 소리를 내거나
(b) 잠깐 앞에 왔다가 작업으로 돌아가는 일이 되풀이되는 프로그램.
"""
from datetime import timedelta

from .classify import REST, STUDY, TASK
from .models import AWAY
from .sanitize import mask
from .store import from_text, to_text

SHORT_SEC = 60
WINDOW = timedelta(minutes=10)
MIN_VISITS = 2
_WORK = (TASK, STUDY)


def observe(store, cfg, record):
    """방금 저장한 틱 하나를 보고 표시를 남긴다."""
    rows = store.judged_between(record.ts - WINDOW, record.ts)
    if not rows or rows[-1]["ts"] != to_text(record.ts):
        return
    now = rows[-1]
    if now["category"] not in _WORK or now["presence"] == AWAY:
        return
    front = now["app"].lower()
    marks = [(a.app.lower(), "sound") for a in record.audio if a.app.lower() != front]
    marks += [(app, "switch") for app in _switched(store, cfg, rows) if app != front]
    store.add_companions(record.ts, marks)


def _runs(cfg, rows) -> list[list[dict]]:
    """같은 프로그램이 끊김 없이 앞에 있던 구간."""
    runs = []
    for row in rows:
        last = runs[-1][-1] if runs else None
        if (last and last["app"].lower() == row["app"].lower()
                and (from_text(row["ts"]) - from_text(last["ts"])).total_seconds()
                <= 3 * cfg.interval_sec):
            runs[-1].append(row)
        else:
            runs.append([row])
    return runs


def _switched(store, cfg, rows) -> list[str]:
    """더 오래 하던 작업 사이에 잠깐 다녀오기를 되풀이한 프로그램."""
    runs = _runs(cfg, rows)
    visits = {}
    for before, visit, after in zip(runs, runs[1:], runs[2:]):
        app = visit[0]["app"].lower()
        if (not app or len(visit) * cfg.interval_sec > SHORT_SEC
                or len(visit) >= len(before)
                or before[-1]["app"].lower() != after[0]["app"].lower()
                or before[-1]["category"] not in _WORK or after[0]["category"] not in _WORK
                or any(_rest_answer(store, app, row) for row in visit)):
            continue
        visits[app] = visits.get(app, 0) + 1
    return [app for app, count in visits.items() if count >= MIN_VISITS]


def _rest_answer(store, app, row) -> bool:
    """내가 그 창을 "휴식"으로 답했는지."""
    answer = row["title"] and store.title_answer(app, mask(row["title"]))
    return bool(answer) and answer["category"] == REST
