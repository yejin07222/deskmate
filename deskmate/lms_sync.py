"""Canvas 응답을 저장 형식으로 바꿔 DB에 넣는다 (요구사항 10, 12)."""
from datetime import timedelta

from .canvas import CanvasError
from .store import to_text
from .times import parse_due

ANNOUNCEMENT_DAYS = 180
OFFLINE_TYPES = {"on_paper", "none"}


def _time(text):
    moment = parse_due(text)
    return None if moment is None else to_text(moment)


def _ended(course, now) -> bool:
    """과목 종료일, 없으면 학기 종료일이 지났는지. 알 수 없으면 False."""
    end = course.get("end_at") or (course.get("term") or {}).get("end_at")
    try:
        moment = parse_due(end)
    except (TypeError, ValueError):
        return False
    return moment is not None and moment < now


def _assignment(raw) -> dict:
    submission = raw.get("submission") or {}
    state = submission.get("workflow_state")
    submitted_at = submission.get("submitted_at")
    submitted = state == "graded" or bool(submitted_at and state != "unsubmitted")
    return {
        "id": raw["id"], "name": raw["name"], "due_at": _time(raw.get("due_at")),
        "url": raw.get("html_url") or "",
        "submitted": int(submitted), "excused": int(bool(submission.get("excused"))),
        "submitted_at": _time(submitted_at), "graded_at": _time(submission.get("graded_at")),
        "online": int(not set(raw.get("submission_types") or ()) <= OFFLINE_TYPES),
    }


def _announcement(raw) -> dict:
    return {"id": raw["id"], "title": raw.get("title") or "",
            "message": raw.get("message") or "", "posted_at": _time(raw.get("posted_at"))}


def refresh_course(client, store, course_id):
    """한 과목의 과제만 다시 읽는다 (제출 확인). 실패하면 CanvasError 이고 안 바뀐다."""
    try:
        assignments = [_assignment(a) for a in client.assignments(course_id)]
    except (AttributeError, KeyError, TypeError, ValueError):
        raise CanvasError("LMS 응답 형식이 잘못됨") from None
    store.replace_assignments(course_id, assignments)


def sync(client, store, now) -> list[str]:
    """실패한 과목 이름 목록. 과목 목록 조회가 실패하면 CanvasError 이고 아무것도 안 바뀐다."""
    # 수강 기간이 제한된 과목은 이름 없이 id 만 온다.
    courses = [(c["id"], c["name"], not _ended(c, now))
               for c in client.courses() if c.get("name")]
    store.set_courses(courses)

    failed = []
    for course_id, name, active in courses:
        if not active:
            continue
        try:
            # 둘 다 끝까지 받은 뒤에만 바꾼다.
            assignments = [_assignment(a) for a in client.assignments(course_id)]
            announcements = [_announcement(a) for a in client.announcements(
                [course_id], now - timedelta(days=ANNOUNCEMENT_DAYS), now)]
        except (CanvasError, AttributeError, KeyError, TypeError, ValueError):
            failed.append(name)
            continue
        store.replace_course(course_id, assignments, announcements)
    store.set_lms_state("synced", to_text(now))
    return failed
