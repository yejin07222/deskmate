"""창 제목에서 파일 이름을 찾고 창을 "항목"으로 바꾼다."""
import re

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
