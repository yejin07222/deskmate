"""이미 저장된 주소 모양의 제목을 "(주소)"로 바꾼다. 행은 지우지 않는다."""
from .privacy import mask_address

_TABLES = ("records", "audio", "window_spans", "web_tabs")


def preview(store) -> list[tuple]:
    """[(표, 바꾸기 전, 바꾼 뒤, 행 수)]."""
    found = []
    for table in _TABLES:
        for title, count in store.title_counts(table):
            masked = mask_address(title)
            if masked != title:
                found.append((table, title, masked, count))
    return found


def apply(store) -> int:
    changes = preview(store)
    store.replace_titles([(table, old, new) for table, old, new, _ in changes])
    return sum(count for *_, count in changes)
