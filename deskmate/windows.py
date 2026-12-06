"""창 제목에서 파일 이름을 찾고 창을 "항목"으로 바꾼다."""
import re

from .privacy import has_excluded_word, redact_title

# 탭 제목이 파일 이름과 우연히 같을 수 있는 프로그램
_NOT_DOCUMENT_APPS = {"chrome.exe", "msedge.exe", "whale.exe", "firefox.exe", "explorer.exe"}

DOCUMENT_EXTENSIONS = (
    "pdf doc docx ppt pptx xls xlsx csv hwp hwpx txt md rtf odt ods odp "
    "png jpg jpeg gif bmp webp svg heic mp4 mkv avi mov wmv webm").split()
# 제목에서 파일로 알아보기만 하고 열지는 않는 것
OTHER_EXTENSIONS = (
    "ipynb py js ts java c h cpp cs html css json xml yaml yml toml ini log sql r m tex zip "
    "exe bat cmd ps1 vbs lnk msi sh").split()

_EXTENSIONS = "|".join(sorted(DOCUMENT_EXTENSIONS + OTHER_EXTENSIONS, key=len, reverse=True))
_FILE = re.compile(rf"^(.*?[^\s.]\.(?:{_EXTENSIONS}))(?![A-Za-z0-9.])", re.IGNORECASE)
_SEPARATOR = re.compile(r"\s+[-—–|]\s+")


def segments(title: str | None) -> list[str]:
    """제목을 " - " 같은 구분자로 나눈다. 앞의 수정 표시는 뗀다."""
    return [s.lstrip("*●• ").strip() for s in _SEPARATOR.split(title or "")]


def file_name(title: str | None) -> str | None:
    """제목 속 파일 이름 (소문자). 확장자가 있는 것만."""
    for segment in segments(title):
        match = _FILE.match(segment)
        if match:
            return re.split(r"[\\/]", match[1])[-1].casefold()
    return None


def window_file(app: str, title: str | None, recent=()) -> str | None:
    """창이 보여 주는 파일 이름. 확장자를 숨긴 제목("report - Word")은 최근 파일과 맞춘다."""
    name = file_name(title)
    if name or app.lower() in _NOT_DOCUMENT_APPS:
        return name
    parts = segments(title)
    if len(parts) < 2 or not parts[0]:
        return None
    stem = parts[0].casefold()
    for path, _ in recent:
        base = re.split(r"[\\/]", path)[-1]
        if base.rpartition(".")[0].casefold() == stem:
            return base.casefold()
    return None


def item_of(app: str, file: str | None) -> tuple[str, str]:
    return ("file", file) if file else ("program", app.lower())


def visible_windows(windows, cfg, recent=()) -> list[tuple]:
    """저장해도 되는 (Window, 파일 이름). 제외 단어 창은 버리고 제외 앱은 제목을 지운다."""
    result = []
    for window in windows:
        if any(has_excluded_word(text, cfg.exclude_words)
               for text in (window.app, window.title, window.exe_path)):
            continue
        title = redact_title(window.app, window.title, cfg.exclude_apps)
        name = window_file(window.app, title, recent) if title else None
        if has_excluded_word(name, cfg.exclude_words):
            name = None
        result.append((type(window)(window.app, window.exe_path, title), name))
    return result


# 브라우저 창 제목은 "DeskMate", "DeskMate - Whale", "DeskMate 외 페이지 2개 - … Edge" 꼴이다.
_OWN_TITLE = re.compile(r"DeskMate(?: 캘린더| 스크린타임)?(?:(?: 외 | and ).*)?"
                        r"(?: - (?:Whale|Chrome|Google Chrome|Mozilla Firefox|.*Edge))?")
_OWN_APPS = {"msedge.exe", "whale.exe", "chrome.exe", "firefox.exe"}
_MINI_APPS = {"python.exe", "pythonw.exe"}
MINI_TITLE = "DeskMate 미니"  # 바탕화면의 작은 아이콘 창 (mini.py)


def is_own_window(app: str, title: str) -> bool:
    """브라우저에 띄운 DeskMate 화면인지. 같은 이름의 폴더나 편집기 창은 아니다."""
    if app.lower() in _MINI_APPS:
        return title == MINI_TITLE
    return app.lower() in _OWN_APPS and bool(_OWN_TITLE.fullmatch(title))
