"""제외 목록에 있는 프로그램의 창 제목 지우기."""


def _normalize(app: str) -> str:
    return app.lower().removesuffix(".exe")


def redact_title(app: str, title: str | None, exclude_apps) -> str | None:
    if _normalize(app) in {_normalize(e) for e in exclude_apps}:
        return None
    return title
