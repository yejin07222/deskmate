"""화면에 할 일과 이어지는 단서가 있는지 (PLAN.md ⑱). 없으면 LLM 에 할 일을 고르게 하지 않는다."""
from . import history
from .classify import named_todos, normalize

MIN_COURSE = 2


def has_clue(store, title, file, todos) -> bool:
    """창 제목, 파일 이름과 경로, 그 제목의 탭 주소 중 한 곳에 할 일 이름이나 과목 이름이 있다."""
    parts = [title or "", file or ""]
    if file:
        parts.append(store.file_paths().get(file, ""))
    if title:
        parts += [url for shown, url in store.web_tab_links() if history.same_title(title, shown)]
    text = " ".join(parts)
    if not normalize(text):
        return False
    haystack = normalize(text)
    if named_todos(text, todos):
        return True
    return any(len(course) >= MIN_COURSE and course in haystack
               for course in (normalize(t.course) for t in todos))
